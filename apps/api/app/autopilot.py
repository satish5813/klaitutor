"""Automatic course setup: one run from the uploaded handout to lessons, slides, mind maps and questions that wait for
one staff review. Staff start it (their decision, audited); every step is logged on the version (meta.autopilot).
Nothing reaches students until staff approve the material and publish it in Review & publish."""
import logging
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select

from app import aiconfig, builds, curriculum, gateway, intake, jobs
from app.db import SessionLocal
from app.models import Asset, AuditLog, Course, CourseVersion, Item, Job, KnowledgeEdge, KnowledgeNode, SourceDocument, SourcePage

log = logging.getLogger("app.autopilot")
STALE_S = 1800  # a "running" record older than this is taken as a crashed run


def _now() -> str:
    return datetime.now(UTC).isoformat()


def ai_on(db, tenant_id) -> bool:
    """Real AI only: sample drafts are never put into a real course automatically."""
    return aiconfig.get(db, tenant_id).mode == "live"


def busy(rec: dict) -> bool:
    return rec.get("state") == "running" and (datetime.now(UTC) - datetime.fromisoformat(rec["started"])).total_seconds() < STALE_S


def start(v: CourseVersion, user_id) -> dict:
    rec = {"state": "running", "started": _now(), "by": str(user_id), "log": []}
    v.meta = {**(v.meta or {}), "autopilot": rec}
    return rec


def run(version_id, user_id) -> None:
    """The background part. Each step commits, so the course page shows progress while it runs."""
    with SessionLocal() as db:
        v = db.get(CourseVersion, version_id)
        rec = dict(v.meta["autopilot"])

        def note(step: str, text: str) -> None:
            rec["log"] = [*rec["log"], {"step": step, "text": text, "at": _now()}]
            v.meta = {**v.meta, "autopilot": dict(rec)}
            db.commit()

        try:
            rec["state"] = _steps(db, v, user_id, note)
        except gateway.AiUnavailable as e:  # budget cap, rate limit or provider down: what is done stays; continue later
            db.rollback()
            rec["state"], rec["error"] = "paused", f"AI stopped: {e}. Raise the AI budget on Costs (or wait), then press Continue."
        except Exception as e:  # recorded for staff; the steps already done stay done
            log.exception("autopilot failed for version %s", version_id)
            db.rollback()
            rec["state"], rec["error"] = "failed", str(e)[:300]
        rec["finished"] = _now()
        v.meta = {**v.meta, "autopilot": dict(rec)}
        db.add(AuditLog(tenant_id=v.tenant_id, actor_id=user_id, action="autopilot.finish", target_type="course_version", target_id=str(v.id),
                        detail={"state": rec["state"], "steps": len(rec["log"])}))
        db.commit()


def _steps(db, v: CourseVersion, user_id, note) -> str:
    course = db.get(Course, v.course_id)
    live = ai_on(db, v.tenant_id)

    # 1. Files: a course page that also names its prerequisite courses' codes is fine; empty or unsafe files are left out.
    docs = list(db.scalars(select(SourceDocument).where(SourceDocument.course_id == course.id)))
    for d in docs:
        if d.status != "needs_review":
            continue
        other = [f for f in d.flags if not (f.startswith("multiple_course_codes:") and course.code in f) and f != "reviewed"]
        if not other:
            d.status, d.flags = "extracted", [*d.flags, "auto_accepted"]
            note("structure", f"Accepted {d.filename}: the other course codes in it are its prerequisite courses.")
        else:
            why = "the file is empty" if any("blank" in f for f in other) else ", ".join(other)
            note("structure", f"Left out {d.filename}: {why}.")
    usable = [d for d in docs if d.status == "extracted"]
    if not usable:
        note("structure", "No readable file. Upload the course page (HTML) or a text PDF, then open this page again.")
        return "stopped"

    # 2. Modules, weeks and topics from the files (rules), unless topics exist.
    concepts = list(db.scalars(select(KnowledgeNode.external_id).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept")))
    if not concepts:
        pages = [{"page_no": pg.page_no, "text": pg.text, "corrected_text": pg.corrected_text, "tables": pg.tables}
                 for d in usable for pg in db.scalars(select(SourcePage).where(SourcePage.document_id == d.id).order_by(SourcePage.page_no))]
        r = curriculum.outline_from_parse(db, v, curriculum.parse_outline(pages), course.code, course.title)
        note("structure", f"Found {r['modules']} modules, {r['weeks']} weeks and {r['concepts']} topics.")

    # 3. AI reading: CO-PO links and levels, topic levels, prerequisites and prerequisite courses.
    if live and not (v.meta.get("ai_proposal") or {}).get("applied"):
        prop = intake.read(db, v, user_id)
        done = intake.apply(db, v, list(intake.PARTS))
        note("outcomes", f"AI read {prop['pages']} pages (₹{Decimal(prop['cost_paise'] or 0) / 100:.2f}) and added: "
             + ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in done.items() if isinstance(n, int) and n) + ".")
    if not v.meta.get("structure_approved"):
        v.meta = {**v.meta, "structure_approved": True, "structure_approved_by": str(user_id), "structure_approved_via": "automatic setup"}
        note("structure", "Structure accepted for building material (you check everything once in Review & publish).")

    # 4. Prerequisite links proposed by the rules or the AI.
    waiting = list(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.status != "approved")))
    for e in waiting:
        e.status = "approved"
    if waiting:
        note("prerequisites", f"Accepted {len(waiting)} prerequisite links.")

    if not live:
        note("material", "Lessons, slides, mind maps and questions need the AI turned on with a Gemini key (Settings → AI setup). "
             "This setup continues by itself when you open the course after that.")
        return "waiting_for_ai"

    # 5. Material for every topic and the earlier topics it needs: lesson, slides, mind map.
    concepts = list(db.scalars(select(KnowledgeNode.external_id).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept")))
    have = set(db.scalars(select(Asset.node_id).where(Asset.version_id == v.id, Asset.kind == "lesson", Asset.origin != "template")))
    todo = [k for k in concepts if k not in have]
    if todo:
        b = builds.create(db, v, {"version_id": str(v.id), "node_ids": todo, "language": "en", "depth": "standard", "formats": list(builds.FORMATS),
                                  "prerequisites": True, "budget_paise": None}, user_id)
        note("material", f"Building lessons, slides and mind maps for {len(todo)} topics and their prerequisite topics.")
        jobs.dispatch(*db.scalars(select(Job.id).where(Job.build_id == b.id, Job.depends_on == [])), wait=True)
        db.expire_all()
        t = builds.totals(db, b)
        made = dict(db.execute(select(Asset.origin, func.count()).where(Asset.version_id == v.id, Asset.kind.in_(("lesson", "slide_deck", "mindmap")))
                               .group_by(Asset.origin)).all())
        note("material", f"Material: {made.get('ai', 0)} lessons, slide decks and mind maps written by AI (₹{Decimal(t['usage_paise']) / 100:.2f})"
             + (f"; {made['template']} are only outlines because the AI stopped, and are written when you continue." if made.get("template") else "."))
        if made.get("template"):
            raise gateway.AiUnavailable("not all material could be written (AI budget or limit)")

    # 6. Draft questions for topics that have none.
    from app.routes.bank import draft_items

    covered = {k for ks in db.scalars(select(Item.knowledge_ids).where(Item.version_id == v.id)) for k in ks}
    made = 0
    for k in [k for k in concepts if k not in covered]:
        made += len(draft_items(db, v, k)["created"])
        db.commit()
    note("bank", f"Drafted {made} questions." if made else "Every topic already has questions.")
    note("review", "Done. Check and approve the lessons and questions in Review & publish; students see nothing until you publish.")
    return "done"
