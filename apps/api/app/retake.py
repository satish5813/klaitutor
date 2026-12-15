"""Pass mark and prepare-then-retake for controlled tests (policy retake-v1). Deterministic; no model decides anything.

Set per test in blueprint.settings["retake"] = {"pass_percent": 50, "quiz_percent": 60}. After a released result below the
pass mark, the next attempt opens only when the learner has prepared: for every topic of the test where they got less than
the pass share right, a practice topic quiz on that topic, finished after the test, at quiz_percent or more. A topic with no
quiz is listed but never blocks. A teacher can open the retake directly (recorded with a reason). Attempt limits still apply.
A result waits for the teacher's release before anything is decided, and nothing here changes a mark."""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Attempt, Blueprint

POLICY = "retake-v1"


def weak_nodes(items: list[dict], pass_percent: float) -> list[str]:
    """Topics of the test, in form order, where the share of marks got is below the pass mark."""
    got: dict[str, list[float]] = {}
    for d in items:
        g = got.setdefault(d["node"], [0.0, 0.0])
        g[0] += d.get("marks") or 0
        g[1] += d.get("out_of") or 0
    return [n for n, (m, t) in got.items() if t and 100 * m / t < pass_percent]


def quizzes_by_node(db: Session, vid) -> dict[str, Blueprint]:
    out = {}
    for b in db.scalars(select(Blueprint).where(Blueprint.version_id == vid, Blueprint.kind == "topic", Blueprint.controlled.is_(False))):
        nodes = {c["knowledge_id"] for c in b.cells}
        if len(nodes) == 1:
            out.setdefault(nodes.pop(), b)
    return out


def state(db: Session, user_id, bp: Blueprint, attempts: list[Attempt], names: dict[str, str]) -> dict | None:
    """attempts: this learner's attempts on bp, newest first. None when the test has no retake rule."""
    rule = (bp.settings or {}).get("retake")
    if not bp.controlled or not rule:
        return None
    pass_pct, quiz_pct = float(rule.get("pass_percent", 50)), float(rule.get("quiz_percent", 60))
    out = {"policy": POLICY, "pass_percent": pass_pct, "quiz_percent": quiz_pct, "state": "not_taken", "percent": None, "prepare": [],
           "unlocked_by_teacher": False}
    done = [a for a in attempts if a.status == "finished"]
    if not done:
        return out
    last = done[0]
    if not last.state.get("released"):
        return out | {"state": "awaiting_release"}
    pct = (last.state.get("result") or {}).get("percent") or 0
    out["percent"] = pct
    if pct >= pass_pct:
        return out | {"state": "passed"}
    quizzes = quizzes_by_node(db, bp.version_id)
    for n in weak_nodes((last.state.get("result") or {}).get("items", []), pass_pct):
        q = quizzes.get(n)
        best = None
        if q:
            for a in db.scalars(select(Attempt).where(Attempt.user_id == user_id, Attempt.blueprint_id == q.id, Attempt.status == "finished",
                                                      Attempt.finished_at > last.finished_at)):
                p = (a.state.get("result") or {}).get("percent")
                best = p if best is None or (p is not None and p > best) else best
        out["prepare"].append({"node": n, "name": names.get(n, n), "quiz_id": str(q.id) if q else None, "best": best,
                               "done": q is None or (best is not None and best >= quiz_pct)})
    unlock = last.state.get("retake_unlocked")
    out["unlocked_by_teacher"] = bool(unlock)
    ready = bool(unlock) or all(x["done"] for x in out["prepare"])
    return out | {"state": "ready" if ready else "prepare", "last_attempt_id": str(last.id)}


def blocks(st: dict | None) -> tuple[str, str] | None:
    """(code, message) when the next attempt may not start yet."""
    if not st:
        return None
    if st["state"] == "awaiting_release":
        return "result_pending", "Your teacher releases the result of your last attempt first. Then you will see whether a retake is needed."
    if st["state"] == "passed":
        return "already_passed", f"You passed this test ({st['percent']}%, pass mark {st['pass_percent']:g}%). No retake is needed."
    if st["state"] == "prepare":
        left = [x["name"] for x in st["prepare"] if not x["done"]]
        return "prepare_first", f"Prepare first: score {st['quiz_percent']:g}% or more on the topic quiz for {', '.join(left)}. Then the retake opens."
    return None


def unlock_id(st: dict) -> uuid.UUID | None:
    return uuid.UUID(st["last_attempt_id"]) if st and st.get("last_attempt_id") else None


if __name__ == "__main__":
    items = [{"node": "A", "marks": 1, "out_of": 1}, {"node": "A", "marks": 0, "out_of": 1}, {"node": "B", "marks": 0, "out_of": 1},
             {"node": "B", "marks": 0, "out_of": 1}, {"node": "C", "marks": 1, "out_of": 1}, {"node": "C", "marks": 1, "out_of": 1}]
    assert weak_nodes(items, 50) == ["B"]  # half right is at the pass mark, not below it
    assert weak_nodes(items, 60) == ["A", "B"]
    assert blocks(None) is None and blocks({"state": "ready"}) is None
    assert blocks({"state": "prepare", "quiz_percent": 60.0, "prepare": [{"name": "Joins", "done": False}, {"name": "CTE", "done": True}]})[1] \
        .endswith("topic quiz for Joins. Then the retake opens.")
    print("retake policy ok")
