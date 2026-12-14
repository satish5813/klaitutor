"""Step 25: cohort analytics and outcome attainment. Deterministic, read-only aggregation over stored evidence.

Attainment (provisional default; the university's own formula must be confirmed and set per course in
course.settings["attainment"]):
  evidence    distinct (learner, question) answers from the configured sources (released exams, approved vivas, released
              rubric grades), latest counts once; marks-weighted
  learner     achieves a CO when earned / possible >= learner_threshold_pct over at least min_evidence pieces;
              fewer pieces = insufficient evidence (not achieved, not failed, excluded from the denominator)
  CO          attainment % = achieved / assessed learners; coverage % = assessed / enrolled; level from `levels`
  PO          strength-weighted mean of CO levels over approved CO-PO links only
  small class suppressed when fewer than min_cohort learners are assessed"""
from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import outcomes
from app.models import (Assignment, Attempt, Course, Enrollment, Grade, Item, KnowledgeNode, KnowledgeState, LearnerPosition, Mapping, MethodFeedback,
                        Offering, Outcome, OutcomeLink, Response, Rubric, Submission, User)

DEFAULT = {"sources": ["exam", "viva", "assignment"], "learner_threshold_pct": 60, "min_evidence": 2, "target_pct": 60,
           "levels": [[60, 3], [50, 2], [40, 1]], "min_cohort": 5, "item_min_n": 5, "cluster_min_learners": 3, "method_min_pairs": 3}
FORMULA = ("A learner achieves a CO when marks earned / marks possible on distinct CO-mapped evidence ≥ {learner_threshold_pct}% over at least "
           "{min_evidence} pieces. CO attainment = achieved ÷ assessed learners. Learners with less evidence are reported as insufficient and "
           "excluded from both counts. PO = strength-weighted mean of CO levels over approved links. Provisional until the university formula "
           "is confirmed.")
LEARNABLE = ("concept", "competency", "foundation")


def config(course) -> dict:
    return DEFAULT | (((course.settings or {}).get("attainment")) or {})


def load(db: Session, off: Offering) -> dict:
    enr = list(db.scalars(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.status == "active")))
    learners = {e.user_id: db.get(User, e.user_id).display_name for e in enr}
    vid = off.current_version_id
    vids = {e.version_id or vid for e in enr} | {vid}
    rows = db.execute(select(Response, Attempt.kind, Attempt.state).join(Attempt, Attempt.id == Response.attempt_id)
                      .where(Response.user_id.in_(learners), Response.version_id.in_(vids))
                      .order_by(Response.created_at, Response.id)).all() if learners else []  # id breaks timestamp ties
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_({r.item_id for r, _, _ in rows})))} if rows else {}
    maps = list(db.scalars(select(Mapping).where(Mapping.version_id.in_(vids))))
    grades = []
    for sub, g, a in db.execute(select(Submission, Grade, Assignment).join(Grade, Grade.submission_id == Submission.id)
                                .join(Assignment, Assignment.id == Submission.assignment_id)
                                .where(Submission.offering_id == off.id, Grade.status == "released", Submission.user_id.in_(learners))).all():
        grades.append((sub, g, a, db.get(Rubric, a.rubric_id) if a.rubric_id else None))
    return {"offering": off, "course": db.get(Course, off.course_id), "learners": learners, "vid": vid, "vids": vids, "rows": rows, "items": items,
            "concept_co": {m.knowledge_id: m.co_code for m in maps if m.target_type == "concept" and m.co_code},
            "question_co": {m.target_ref: m.co_code for m in maps if m.target_type == "question" and m.co_code},
            "criterion_co": {m.target_ref: m.co_code for m in maps if m.target_type == "rubric_criterion" and m.co_code},
            "cos": list(db.scalars(select(Outcome).where(Outcome.version_id == vid, Outcome.kind == "CO").order_by(Outcome.code))),
            "pos": list(db.scalars(select(Outcome).where(Outcome.version_id == vid, Outcome.kind.in_(("PO", "PSO"))).order_by(Outcome.kind, Outcome.code))),
            "links": list(db.scalars(select(OutcomeLink).where(OutcomeLink.version_id == vid))),
            "nodes": list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.kind.in_(LEARNABLE))
                                     .order_by(KnowledgeNode.position))),
            "states": list(db.scalars(select(KnowledgeState).where(KnowledgeState.user_id.in_(learners), KnowledgeState.version_id.in_(vids)))),
            "positions": list(db.scalars(select(LearnerPosition).where(LearnerPosition.user_id.in_(learners), LearnerPosition.version_id.in_(vids)))),
            "feedback": list(db.scalars(select(MethodFeedback).where(MethodFeedback.user_id.in_(learners), MethodFeedback.version_id.in_(vids)))),
            "grades": grades}


def _co_of_item(d: dict, it: Item) -> str | None:
    return it.co_code or d["question_co"].get(it.external_id) or next((d["concept_co"][k] for k in it.knowledge_ids if k in d["concept_co"]), None)


def evidence(d: dict, cfg: dict) -> list[dict]:
    """Outcome evidence rows {learner, item, co, earned, possible, at, source}, de-duplicated per learner and question."""
    out = []
    for r, kind, state in d["rows"]:
        if kind not in cfg["sources"] or r.correct is None or (kind == "exam" and not (state or {}).get("released")):
            continue
        it = d["items"][r.item_id]
        co = _co_of_item(d, it)
        if co:
            out.append({"learner": r.user_id, "item": str(r.item_id), "co": co, "earned": it.marks if r.correct else 0.0, "possible": it.marks,
                        "at": r.created_at.isoformat(), "source": kind})
    if "assignment" in cfg["sources"]:
        for sub, g, a, rub in d["grades"]:
            crit = {c["id"]: c for c in (rub.criteria if rub else [])}
            for c in g.criteria:
                meta = crit.get(c["id"], {})
                kid = meta.get("knowledge_id") or (a.node_ids[0] if len(a.node_ids) == 1 else "")
                co = d["criterion_co"].get(f"{rub.external_id}:{c['id']}" if rub else "") or d["concept_co"].get(kid)
                if co and c.get("max"):
                    out.append({"learner": sub.user_id, "item": f"rubric:{a.id}:{c['id']}", "co": co, "earned": float(c["score"]), "possible": float(c["max"]),
                                "at": g.updated_at.isoformat(), "source": "assignment"})
    return outcomes.distinct_evidence(out)


def level(pct: float | None, levels) -> int | None:
    if pct is None:
        return None
    return next((lv for cut, lv in sorted(levels, reverse=True) if pct >= cut), 0)


def attainment(d: dict, cfg: dict | None = None, drill: bool = False) -> dict:
    cfg = cfg or config(d["course"])
    ev = evidence(d, cfg)
    by: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: {"n": 0, "earned": 0.0, "possible": 0.0}))
    for e in ev:
        x = by[e["co"]][e["learner"]]
        x["n"] += 1
        x["earned"] += e["earned"]
        x["possible"] += e["possible"]
    enrolled = len(d["learners"])
    cos = []
    for o in d["cos"]:
        per = by.get(o.code, {})
        detail, achieved, insufficient = [], 0, 0
        for uid, name in sorted(d["learners"].items(), key=lambda kv: kv[1]):
            x = per.get(uid)
            if not x or x["n"] < cfg["min_evidence"] or not x["possible"]:
                insufficient += bool(x)
                detail.append({"learner": name, "evidence": x["n"] if x else 0, "earned": x["earned"] if x else 0, "possible": x["possible"] if x else 0,
                               "percent": None, "result": "insufficient_evidence" if x else "no_evidence"})
                continue
            pct = round(100 * x["earned"] / x["possible"], 2)
            ok = pct >= cfg["learner_threshold_pct"]
            achieved += ok
            detail.append({"learner": name, "evidence": x["n"], "earned": x["earned"], "possible": x["possible"], "percent": pct,
                           "result": "achieved" if ok else "not_achieved"})
        assessed = sum(1 for r in detail if r["percent"] is not None)
        row = {"co": o.code, "text": o.text, "official": o.official, "target_btl": o.target_btl, "enrolled": enrolled, "assessed": assessed,
               "insufficient": insufficient, "no_evidence": enrolled - assessed - insufficient,
               "coverage_pct": round(100 * assessed / enrolled, 1) if enrolled else None, "target_pct": cfg["target_pct"]}
        if assessed < cfg["min_cohort"]:
            row |= {"status": "suppressed" if assessed else "insufficient_evidence", "achieved": None, "attainment_pct": None, "level": None, "gap": None,
                    "reason": f"Fewer than {cfg['min_cohort']} learners have enough evidence" if assessed else "No learner has enough evidence yet"}
        else:
            pct = round(100 * achieved / assessed, 1)
            row |= {"status": "meets_target" if pct >= cfg["target_pct"] else "below_target", "achieved": achieved, "attainment_pct": pct,
                    "level": level(pct, cfg["levels"]), "gap": round(cfg["target_pct"] - pct, 1), "reason": None}
        if drill and row["status"] not in ("suppressed",):
            row["learners"] = detail
        cos.append(row)
    lv = {c["co"]: c["level"] for c in cos}
    pos = []
    for p in d["pos"]:
        used = [lk for lk in d["links"] if lk.po_code == p.code and lk.approved and lv.get(lk.co_code) is not None]
        excluded = [{"co": lk.co_code, "reason": "link not approved" if not lk.approved else "CO has no reportable level"}
                    for lk in d["links"] if lk.po_code == p.code and lk not in used]
        w = sum(lk.strength for lk in used)
        value = round(sum(lk.strength * lv[lk.co_code] for lk in used) / w, 2) if w else None
        pos.append({"po": p.code, "kind": p.kind, "official": p.official, "value": value,
                    "from": [{"co": lk.co_code, "strength": lk.strength, "level": lv[lk.co_code]} for lk in used], "excluded": excluded})
    return {"config": {k: cfg[k] for k in ("sources", "learner_threshold_pct", "min_evidence", "target_pct", "levels", "min_cohort")},
            "formula": FORMULA.format(**cfg), "provisional": True, "enrolled": enrolled, "evidence_rows": len(ev), "cos": cos, "pos": pos}


def heatmap(d: dict) -> dict:
    st = {(s.user_id, s.node_id): s.status for s in d["states"]}
    nodes = d["nodes"]
    grid = [{"learner_id": str(uid), "learner": name, "cells": [st.get((uid, n.external_id), "unknown") for n in nodes]}
            for uid, name in sorted(d["learners"].items(), key=lambda kv: kv[1])]
    counts = [dict(Counter(st.get((uid, n.external_id), "unknown") for uid in d["learners"])) for n in nodes]
    return {"nodes": [{"id": n.external_id, "name": n.name} for n in nodes], "learners": grid, "counts": counts}


def btl_evidence(d: dict) -> list[dict]:
    agg: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: {"answers": 0, "correct": 0, "learners": set()}))
    for r, _, _ in d["rows"]:
        if r.correct is None or r.repeat:
            continue
        x = agg[r.node_id][r.btl]
        x["answers"] += 1
        x["correct"] += bool(r.correct)
        x["learners"].add(r.user_id)
    names = {n.external_id: n.name for n in d["nodes"]}
    return [{"node": k, "name": names.get(k, k), "levels": [{"btl": b, "answers": v["answers"], "correct": v["correct"], "learners": len(v["learners"])}
                                                          for b, v in sorted(lv.items())]} for k, lv in agg.items()]


def question_quality(d: dict, cfg: dict) -> list[dict]:
    """Facility (share correct) and upper-lower discrimination on each learner's first answer; small samples are flagged, not judged."""
    first: dict[tuple, Response] = {}
    for r, _, _ in d["rows"]:
        if r.correct is not None:
            first.setdefault((r.item_id, r.user_id), r)
    total = defaultdict(lambda: [0, 0])
    for r in first.values():
        total[r.user_id][0] += bool(r.correct)
        total[r.user_id][1] += 1
    ability = {u: c / n for u, (c, n) in total.items()}
    per: dict = defaultdict(list)
    for (iid, uid), r in first.items():
        per[iid].append((ability[uid], bool(r.correct), r.answer.get("value")))
    out = []
    for iid, xs in per.items():
        it = d["items"][iid]
        n = len(xs)
        row = {"item_id": str(iid), "external_id": it.external_id, "type": it.type, "node": it.knowledge_ids[0] if it.knowledge_ids else None, "n": n,
               "facility": round(sum(c for _, c, _ in xs) / n, 2)}
        if n < cfg["item_min_n"]:
            out.append(row | {"discrimination": None, "flags": ["insufficient_responses"]})
            continue
        xs.sort(key=lambda x: x[0])
        k = max(1, round(0.27 * n))
        disc = round(sum(c for _, c, _ in xs[-k:]) / k - sum(c for _, c, _ in xs[:k]) / k, 2)
        flags = [f for f, on in (("very_easy", row["facility"] > 0.9), ("very_hard", row["facility"] < 0.2), ("negative_discrimination", disc < 0),
                                 ("weak_discrimination", 0 <= disc < 0.2)) if on]
        choices = Counter(str(v) for _, c, v in xs if not c) if it.type in ("mcq", "multi") else None
        out.append(row | {"discrimination": disc, "flags": flags, "common_wrong_choices": choices.most_common(3) if choices else None})
    return sorted(out, key=lambda r: (not r["flags"] or r["flags"] == ["insufficient_responses"], r["external_id"]))


def error_clusters(d: dict, cfg: dict) -> list[dict]:
    """The same error pattern across several learners points at the material or the question, not at the learners."""
    seen: dict[tuple, set] = defaultdict(set)
    for r, _, _ in d["rows"]:
        if r.correct is False and r.tag:
            seen[(r.node_id, r.tag)].add(r.user_id)
    names = {n.external_id: n.name for n in d["nodes"]}
    return [{"node": node, "name": names.get(node, node), "tag": tag, "learners": len(us), "share_pct": round(100 * len(us) / len(d["learners"]))}
            for (node, tag), us in sorted(seen.items(), key=lambda kv: -len(kv[1])) if len(us) >= cfg["cluster_min_learners"]]


def method_gains(d: dict, cfg: dict) -> list[dict]:
    """Per method: share correct on that concept before vs after a learner first used it (non-repeat answers only)."""
    first_use: dict[tuple, object] = {}
    for x in d["positions"]:
        m = x.format.split(":")[0]
        if m != "map":
            k = (x.user_id, x.node_id, m)
            first_use[k] = min(first_use.get(k, x.updated_at), x.updated_at)
    for x in d["feedback"]:
        k = (x.user_id, x.node_id, x.method)
        first_use[k] = min(first_use.get(k, x.created_at), x.created_at)
    by_un: dict[tuple, list] = defaultdict(list)
    for r, _, _ in d["rows"]:
        if r.correct is not None and not r.repeat:
            by_un[(r.user_id, r.node_id)].append(r)
    agg: dict[str, list] = defaultdict(list)
    for (uid, node, m), t in first_use.items():
        rs = by_un.get((uid, node), [])
        pre, post = [r.correct for r in rs if r.created_at < t], [r.correct for r in rs if r.created_at >= t]
        if pre and post:
            agg[m].append(sum(post) / len(post) - sum(pre) / len(pre))
    return [{"method": m, "pairs": len(g), "gain_points": round(100 * sum(g) / len(g)) if len(g) >= cfg["method_min_pairs"] else None,
             "status": "ok" if len(g) >= cfg["method_min_pairs"] else "insufficient_evidence"} for m, g in sorted(agg.items())]


if __name__ == "__main__":
    assert level(59.9, DEFAULT["levels"]) == 2 and level(60, DEFAULT["levels"]) == 3 and level(10, DEFAULT["levels"]) == 0 and level(None, []) is None
    print("analytics ok")
