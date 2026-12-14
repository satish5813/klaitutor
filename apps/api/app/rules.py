"""Rule engine: the only writer of knowledge_state. Every change is a Decision with a replayable, pseudonymous snapshot."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Course, CourseVersion, Decision, KnowledgeState

DIAG_STATUS = {"correct": "developing", "confirmed": "developing", "mixed": "learning", "gap": "support"}


def _state(db: Session, tenant_id, user_id, vid, node: str) -> KnowledgeState:
    s = db.scalar(select(KnowledgeState).where(KnowledgeState.user_id == user_id, KnowledgeState.version_id == vid, KnowledgeState.node_id == node))
    if s is None:
        s = KnowledgeState(tenant_id=tenant_id, user_id=user_id, version_id=vid, node_id=node, status="unknown", evidence_count=0)
        db.add(s)
    return s


def decide(db: Session, *, tenant_id, user_id, vid, node: str, status: str | None, action: str, reason: str, evidence: list, snapshot: dict,
           policy: str, target: str | None = None, return_node: str | None = None, level: int | None = None, touch_state: bool = True) -> Decision:
    now = datetime.now(UTC)
    d = Decision(tenant_id=tenant_id, user_id=user_id, version_id=vid, node_id=node, action=action, reason_code=reason,
                 evidence_ids=[str(x) for x in evidence], target_node=target, return_node=return_node, policy_version=policy,
                 snapshot=snapshot, created_at=now)
    db.add(d)
    db.flush()
    if not touch_state:
        return d
    s = _state(db, tenant_id, user_id, vid, node)
    if status and s.status != "verified":  # a diagnostic never downgrades verified mastery
        s.status = status
    if level and (s.level or 0) < level and status in ("developing", "verified"):
        s.level = level
    s.evidence_count = (s.evidence_count or 0) + len(evidence)
    s.last_evidence_at, s.updated_at, s.decision_id = now, now, d.id
    return d


def apply_diagnostic(db: Session, attempt, responses: list, result: dict) -> list[Decision]:
    by_node: dict[str, list] = {}
    for r in responses:
        by_node.setdefault(r.node_id, []).append(r)
    out = []
    for n in result["nodes"]:
        status = DIAG_STATUS.get(n["result"])
        if not status:
            continue  # unassessed, pending marking, not asked or already known: no change
        rs = by_node.get(n["id"], [])
        reason = {"gap": "diag_gap_earliest" if n["id"] in result["earliest_gap"] else "diag_gap", "mixed": "diag_mixed",
                  "confirmed": "diag_prior_confirmed"}.get(n["result"], "diag_correct")
        action = {"support": "support", "learning": "learn", "developing": "practice"}[status]
        snap = {"policy": result["policy"], "attempt": str(attempt.id), "node": n["id"], "result": n["result"], "prior": n["prior"], "status": status,
                "responses": [{"id": str(r.id), "item": str(r.item_id), "rev": r.item_revision, "correct": r.correct, "tag": r.tag} for r in rs]}
        out.append(decide(db, tenant_id=attempt.tenant_id, user_id=attempt.user_id, vid=attempt.version_id, node=n["id"], status=status,
                          action=action, reason=reason, evidence=[r.id for r in rs], snapshot=snap, policy=result["policy"],
                          target=n["id"], return_node=attempt.target_node,
                          level=max((r.btl for r in rs if r.correct), default=None)))
    return out


# ---------------------------------------------------------------- step 17: policy evaluation
def gather(db: Session, user_id, vid, node: str, *, now: datetime, help: bool = False, exam_mode: bool = False,
           return_node: str | None = None, visited: list | None = None, recall_failed: bool = False) -> tuple[dict, list]:
    """Build the pseudonymous policy input for one concept (ids only) and the response ids it uses."""
    from app import graph
    from app.diagnostic import edges
    from app.models import Asset, Course, CourseVersion, Item, KnowledgeNode, LearnerPosition, MethodFeedback, Response

    v = db.get(CourseVersion, vid)
    course = db.get(Course, v.course_id)
    kn = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.external_id == node))
    e = edges(db, vid)
    pre = graph.prerequisites(e, node)
    states = {s.node_id: s for s in db.scalars(select(KnowledgeState).where(
        KnowledgeState.user_id == user_id, KnowledgeState.version_id == vid, KnowledgeState.node_id.in_([*pre, node])))}
    rows = db.execute(select(Response, Item.dimension).join(Item, Item.id == Response.item_id).where(
        Response.user_id == user_id, Response.version_id == vid, Response.node_id == node, Response.repeat.is_(False)).order_by(Response.created_at)).all()
    evidence = [{"id": str(r.id), "item": str(r.item_id), "correct": r.correct, "hinted": r.hinted, "dimension": dim, "btl": r.btl,
                 "context": r.context, "transfer": r.is_transfer, "at": r.created_at.isoformat()} for r, dim in rows]
    evidence += rubric_evidence(db, user_id, vid, node, kn)
    scored = [r for r, _ in rows if r.correct is not None]
    errs = 0
    for r in reversed(scored):
        if r.correct:
            break
        errs += 1
    last_ok = max((r.created_at for r in scored if r.correct), default=None)
    cycles = len([d for d in db.scalars(select(Decision).where(Decision.user_id == user_id, Decision.version_id == vid, Decision.node_id == node,
                                                                Decision.action.in_(("alternative", "remediate"))))
                  if last_ok is None or d.created_at > last_ok])
    alts = list(db.scalars(select(Asset).where(Asset.version_id == vid, Asset.node_id == node, Asset.status == "approved",
                                               Asset.kind.in_(("alternative", "misconception")))))
    methods = sorted({a.method for a in alts if a.kind == "alternative"})
    tag_methods = {a.content.get("id"): a.content.get("methods", []) for a in alts if a.kind == "misconception"}
    pos = db.scalars(select(LearnerPosition).where(LearnerPosition.user_id == user_id, LearnerPosition.version_id == vid, LearnerPosition.node_id == node)
                     .order_by(LearnerPosition.updated_at.desc()))
    fb = list(db.scalars(select(MethodFeedback).where(MethodFeedback.user_id == user_id, MethodFeedback.version_id == vid,
                                                      MethodFeedback.node_id == node).order_by(MethodFeedback.created_at.desc())))
    used = sorted([(x.updated_at, x.format.split(":")[0]) for x in pos if x.format.split(":")[0] in methods]
                  + [(x.created_at, x.method) for x in fb if x.outcome in ("opened", "helped", "not_helped")], reverse=True)
    last_method = used[0][1] if used else None
    helped = list(dict.fromkeys(x.method for x in fb if x.outcome == "helped"))
    unhelpful = sorted({x.method for x in fb if x.outcome == "not_helped"})
    st = states.get(node)
    inp = {"node": node, "target_btl": int((kn.attrs or {}).get("btl") or (2 if kn.kind == "foundation" else 3)) if kn else 3,
           "evidence": evidence, "now": now.isoformat(), "help": help, "exam_mode": exam_mode,
           "prereqs": [{"node": p, "status": states[p].status if p in states else "unknown",
                        "last_evidence_at": states[p].last_evidence_at.isoformat() if p in states and states[p].last_evidence_at else None} for p in pre],
           "methods": methods, "last_method": last_method, "helped_methods": helped, "unhelpful_methods": unhelpful,
           "recent_tags": [r.tag for r in reversed(scored) if r.correct is False and r.tag][:3],
           "tag_methods": tag_methods, "consecutive_errors": errs, "remediation_cycles": cycles,
           "review_due": bool(st and st.status == "verified" and st.revision_due_at and st.revision_due_at <= now),
           "visited": visited or [], "return_node": return_node, "config": (course.settings or {}).get("policy")}
    if recall_failed:
        inp["recall_failed"] = True
    return inp, [r.id for r, _ in rows]


RUBRIC_PASS = 0.6  # share of a criterion's marks that counts as a correct observation for coaching (not for marks)


def rubric_evidence(db: Session, user_id, vid, node: str, kn) -> list[dict]:
    """Released rubric grades whose criteria are tagged with this concept, one observation per criterion and submission."""
    from app.models import Assignment, Grade, Rubric, Submission

    btl = int((kn.attrs or {}).get("btl") or 3) if kn else 3
    out = []
    q = (select(Grade, Assignment, Rubric).join(Submission, Submission.id == Grade.submission_id).join(Assignment, Assignment.id == Submission.assignment_id)
         .join(Rubric, Rubric.id == Assignment.rubric_id).where(Submission.user_id == user_id, Assignment.version_id == vid, Grade.status == "released"))
    for g, a, rub in db.execute(q):
        meta = {c["id"]: c for c in rub.criteria}
        for c in g.criteria:
            m = meta.get(c["id"], {})
            kid = m.get("knowledge_id") or (a.node_ids[0] if len(a.node_ids) == 1 else None)  # single-concept work tags every criterion
            if kid == node and c.get("max"):
                out.append({"id": f"grade:{g.id}:{c['id']}", "item": f"rubric:{a.id}:{c['id']}", "correct": c["score"] / c["max"] >= RUBRIC_PASS,
                            "hinted": False, "dimension": m.get("dimension") or "application", "btl": btl, "context": "assignment", "transfer": False,
                            "at": g.updated_at.isoformat()})
    return out


def evaluate(db: Session, tenant_id, user_id, vid, node: str, *, now: datetime, persist: bool = True, **kw) -> dict:
    from app import policy
    from app.models import Asset

    inp, ids = gather(db, user_id, vid, node, now=now, **kw)
    out = policy.decide(inp)
    if out["method"]:
        a = db.scalar(select(Asset.id).where(Asset.version_id == vid, Asset.node_id == out["target"], Asset.kind == "alternative",
                                              Asset.method == out["method"], Asset.status == "approved"))
        out["asset_id"] = str(a) if a else None
    if not persist:
        return out
    m = out["mastery"]
    status = None if m["status"] == "unknown" or out["action"] == "hold" else m["status"]
    d = decide(db, tenant_id=tenant_id, user_id=user_id, vid=vid, node=node, status=status, action=out["action"], reason=out["reason"],
               evidence=[], snapshot={"input": inp, "output": out}, policy=policy.VERSION, target=out["target"], return_node=out["return_node"],
               touch_state=out["action"] != "hold")
    d.evidence_ids = [str(x) for x in ids]
    d.asset_id = uuid.UUID(out["asset_id"]) if out.get("asset_id") else None
    d.review_at = datetime.fromisoformat(out["review_at"]) if out["review_at"] else None
    if out["action"] == "hold":  # controlled assessment: no tutoring state until results are released
        return out | {"decision_id": str(d.id)}
    s = _state(db, tenant_id, user_id, vid, node)
    if status:
        s.status = status  # the policy may reopen support when recall fails
    s.evidence_count = len(ids)
    s.transfer_count = int(m["transfer"])
    s.retained = m["retained"]
    s.level = inp["target_btl"] if status == "verified" else s.level
    s.revision_due_at = d.review_at or s.revision_due_at
    if s.status == "verified":  # spaced recall takes over the review date once a concept is verified
        from app import retention
        v = db.get(CourseVersion, vid)
        sched = retention.ensure(db, tenant_id, user_id, vid, node, now, retention.intervals(db.get(Course, v.course_id)))
        s.revision_due_at = sched.due_at
    return out | {"decision_id": str(d.id)}
