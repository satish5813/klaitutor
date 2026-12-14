"""Step 25: faculty cohort views, intervention inbox and the outcome attainment report (JSON, CSV, PDF). Staff of the offering only;
every view of named learner evidence and every export is audited."""
import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response as Raw
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import analytics, diagnostic
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import (Attempt, Blueprint, Course, Decision, Enrollment, Intervention, KnowledgeState, Offering, Response, ReviewSchedule,
                        User)
from app.pdftext import text_pdf
from app.security import Principal, audit, current_principal

router = APIRouter(tags=["reports"])
STAFF = ("faculty", "coordinator", "admin", "auditor")


class InterventionIn(BaseModel):
    status: str = Field(pattern="^(open|done|dismissed)$")
    note: str = Field("", max_length=2000)


def _now() -> datetime:
    return datetime.now(UTC)


def _offering(db: Session, p: Principal, oid, *roles) -> Offering:
    off = db.get(Offering, oid)
    if off is None or off.tenant_id != p.tenant_id or not p.staff_for_offering(off, *(roles or STAFF)):
        raise not_found("cohort")
    return off


def refresh_inbox(db: Session, off: Offering, d: dict, cfg: dict) -> None:
    """Idempotent: each suggestion has a stable key; a dismissed or done suggestion is not reopened."""
    now, rows = _now(), []
    for c in analytics.error_clusters(d, cfg):
        rows.append({"key": f"cluster:{c['node']}:{c['tag']}", "kind": "content_review", "node_id": c["node"], "user_id": None,
                     "title": f"{c['learners']} learners show the same error pattern on {c['name']} ({c['tag']}). Review the explanation, examples and "
                              f"questions for this concept.", "detail": c})
    names = {n.external_id: n.name for n in d["nodes"]}
    latest: dict[tuple, Decision] = {}
    for dec in db.scalars(select(Decision).where(Decision.user_id.in_(d["learners"]), Decision.version_id.in_(d["vids"])).order_by(Decision.created_at)):
        latest[(dec.user_id, dec.node_id)] = dec
    for (uid, node), dec in latest.items():
        if dec.action == "faculty_support":
            rows.append({"key": f"support:{uid}:{node}", "kind": "learner_support", "node_id": node, "user_id": uid,
                         "title": f"{d['learners'][uid]} has tried {names.get(node, node)} several ways without progress. A short conversation may help.",
                         "detail": {"reason": dec.reason_code, "decision": str(dec.id)}})
    for s in db.scalars(select(ReviewSchedule).where(ReviewSchedule.user_id.in_(d["learners"]), ReviewSchedule.version_id.in_(d["vids"]),
                                                     ReviewSchedule.due_at < now - timedelta(days=14))):
        rows.append({"key": f"recall:{s.id}:{s.due_at.date()}", "kind": "overdue_recall", "node_id": s.node_id, "user_id": s.user_id,
                     "title": f"{d['learners'][s.user_id]} has a recall on {names.get(s.node_id, s.node_id)} overdue by more than two weeks.",
                     "detail": {"due_at": s.due_at.isoformat()}})
    if rows:
        db.execute(insert(Intervention).values([r | {"tenant_id": off.tenant_id, "offering_id": off.id, "status": "open", "created_at": now, "updated_at": now}
                                                for r in rows]).on_conflict_do_nothing(index_elements=["offering_id", "key"]))


def _inbox(db: Session, off: Offering) -> list[dict]:
    return [{"id": str(i.id), "kind": i.kind, "node": i.node_id, "title": i.title, "status": i.status, "note": i.note, "detail": i.detail,
             "learner_id": str(i.user_id) if i.user_id else None, "created_at": i.created_at.isoformat()}
            for i in db.scalars(select(Intervention).where(Intervention.offering_id == off.id)
                                .order_by(Intervention.status != "open", Intervention.created_at))]


@router.get("/faculty/cohorts")
def cohorts(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    out = []
    for off in db.scalars(select(Offering).where(Offering.tenant_id == p.tenant_id).order_by(Offering.title)):
        if not p.staff_for_offering(off, *STAFF):
            continue
        n = db.scalar(select(func.count()).select_from(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.status == "active"))
        inbox = db.scalar(select(func.count()).select_from(Intervention).where(Intervention.offering_id == off.id, Intervention.status == "open"))
        out.append({"id": str(off.id), "title": off.title, "learners": n, "open_interventions": inbox,
                    "course": db.get(Course, off.course_id).code})
    return out


@router.get("/faculty/cohorts/{offering_id}")
def cohort(offering_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off = _offering(db, p, offering_id)
    d = analytics.load(db, off)
    cfg = analytics.config(d["course"])
    if p.staff_for_offering(off, "faculty", "coordinator", "admin"):  # auditors read; they do not create suggestions
        refresh_inbox(db, off, d, cfg)
    att = analytics.attainment(d, cfg)
    audit(db, request, p, "evidence.access", "cohort", off.id, view="cohort")
    db.commit()
    return {"offering": {"id": str(off.id), "title": off.title}, "learners": len(d["learners"]), "heatmap": analytics.heatmap(d),
            "btl": analytics.btl_evidence(d), "questions": analytics.question_quality(d, cfg), "error_clusters": analytics.error_clusters(d, cfg),
            "method_gains": analytics.method_gains(d, cfg), "co_gap": [{k: c[k] for k in ("co", "status", "attainment_pct", "target_pct", "gap",
                                                                                     "coverage_pct", "reason")} for c in att["cos"]],
            "inbox": _inbox(db, off), "suppression": {"min_cohort": cfg["min_cohort"]},
            "note": "Class patterns point at material and questions first. Nothing here is a judgement about a learner."}


@router.get("/faculty/cohorts/{offering_id}/learners/{user_id}")
def learner(offering_id: uuid.UUID, user_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off = _offering(db, p, offering_id)
    enr = db.scalar(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.user_id == user_id))
    if enr is None:
        raise not_found("learner")
    vid = enr.version_id or off.current_version_id
    names = diagnostic.names_for(db, vid)
    states = {s.node_id: s for s in db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == user_id, KnowledgeState.version_id == vid))}
    timeline = []
    q = select(Attempt).where(Attempt.user_id == user_id, Attempt.offering_id == off.id).order_by(Attempt.started_at.desc()).limit(100)
    for a in db.scalars(q):
        rs = list(db.scalars(select(Response).where(Response.attempt_id == a.id)))
        res = (a.state or {}).get("result") or {}
        title = db.get(Blueprint, a.blueprint_id).title if a.blueprint_id else None
        timeline.append({"id": str(a.id), "kind": a.kind, "status": a.status, "node": a.target_node, "title": title, "started_at": a.started_at.isoformat(),
                         "finished_at": a.finished_at.isoformat() if a.finished_at else None,
                         "answers": len(rs), "correct": sum(bool(r.correct) for r in rs), "hinted": sum(r.hinted for r in rs),
                         "marks": f"{res.get('marks')} / {res.get('total')}" if a.kind == "exam" and "marks" in res else None,
                         "released": bool((a.state or {}).get("released")) if a.kind == "exam" else None})
    audit(db, request, p, "evidence.access", "learner", user_id, offering=str(off.id))
    db.commit()
    return {"learner": {"id": str(user_id), "name": db.get(User, user_id).display_name},
            "nodes": [{"id": n, "name": nm, "status": states[n].status if n in states else "unknown", "level": states[n].level if n in states else None,
                       "evidence": states[n].evidence_count if n in states else 0,
                       "revision_due_at": states[n].revision_due_at.isoformat() if n in states and states[n].revision_due_at else None}
                      for n, nm in names.items()],
            "timeline": timeline,
            "recalls": [{"node": s.node_id, "stage": s.stage, "due_at": s.due_at.isoformat(), "history": s.history[-5:]}
                        for s in db.scalars(select(ReviewSchedule).where(ReviewSchedule.user_id == user_id, ReviewSchedule.version_id == vid))]}


@router.put("/faculty/interventions/{intervention_id}")
def resolve(intervention_id: uuid.UUID, body: InterventionIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    i = db.get(Intervention, intervention_id)
    if i is None or i.tenant_id != p.tenant_id:
        raise not_found("intervention")
    _offering(db, p, i.offering_id, "faculty", "coordinator", "admin")
    i.status, i.note, i.resolved_by, i.updated_at = body.status, body.note or i.note, p.id, _now()
    audit(db, request, p, "intervention.update", "intervention", i.id, status=body.status)
    db.commit()
    return {"id": str(i.id), "status": i.status, "note": i.note}


def _csv(rep: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# Outcome attainment (provisional formula)", rep["formula"]])
    w.writerow(["co", "status", "enrolled", "assessed", "insufficient", "no_evidence", "coverage_pct", "achieved", "attainment_pct", "target_pct", "gap",
                "level"])
    for c in rep["cos"]:
        w.writerow([c["co"], c["status"], c["enrolled"], c["assessed"], c["insufficient"], c["no_evidence"], c["coverage_pct"], c["achieved"],
                    c["attainment_pct"], c["target_pct"], c["gap"], c["level"]])
    w.writerow([])
    w.writerow(["po", "value", "from", "excluded"])
    for x in rep["pos"]:
        w.writerow([x["po"], x["value"], "; ".join(f"{f['co']} level {f['level']} x{f['strength']}" for f in x["from"]),
                    "; ".join(f"{e['co']}: {e['reason']}" for e in x["excluded"])])
    if any("learners" in c for c in rep["cos"]):
        w.writerow([])
        w.writerow(["co", "learner", "evidence", "earned", "possible", "percent", "result"])
        for c in rep["cos"]:
            for r in c.get("learners", []):
                w.writerow([c["co"], r["learner"], r["evidence"], r["earned"], r["possible"], r["percent"], r["result"]])
    return buf.getvalue()


def _pdf(off: Offering, rep: dict) -> bytes:
    lines = [f"Offering: {off.title}", f"Generated (UTC): {_now().isoformat(timespec='minutes')}", "", "How it is calculated:", rep["formula"], ""]
    for c in rep["cos"]:
        figures = (f"{c['achieved']} of {c['assessed']} assessed achieved = {c['attainment_pct']}% (target {c['target_pct']}%, level {c['level']})"
                   if c["attainment_pct"] is not None else c["reason"])
        lines.append(f"{c['co']}: {figures}. Coverage {c['coverage_pct']}% of {c['enrolled']} enrolled; {c['insufficient']} with insufficient evidence; "
                     f"{c['no_evidence']} with none.")
        for r in c.get("learners", []):
            lines.append(f"    {r['learner']}: {r['earned']} / {r['possible']} over {r['evidence']} piece(s) -> {r['result']}")
    lines.append("")
    for x in rep["pos"]:
        lines.append(f"{x['po']}: {x['value'] if x['value'] is not None else 'not reportable'}"
                     + (f" (excluded: {', '.join(e['co'] + ' ' + e['reason'] for e in x['excluded'])})" if x["excluded"] else ""))
    return text_pdf("Outcome attainment report (provisional)", lines)


@router.get("/reports/attainment")
def attainment(offering_id: uuid.UUID, request: Request, format: str = "json", drill: bool = False, db: Session = Depends(get_db),
               p: Principal = Depends(current_principal)):
    if format not in ("json", "csv", "pdf"):
        raise ApiError(422, "bad_format", "format must be json, csv or pdf")
    off = _offering(db, p, offering_id)
    d = analytics.load(db, off)
    rep = analytics.attainment(d, drill=drill) | {"offering": {"id": str(off.id), "title": off.title}}
    audit(db, request, p, "report.attainment", "offering", off.id, format=format, drill=drill)
    db.commit()
    if format == "json":
        return rep
    name = f"attainment-{off.external_id}"
    headers = {"Content-Disposition": f'attachment; filename="{name}.{format}"', "Cache-Control": "no-store"}
    if format == "csv":
        return Raw(_csv(rep), media_type="text/csv; charset=utf-8", headers=headers)
    return Raw(_pdf(off, rep), media_type="application/pdf", headers=headers)
