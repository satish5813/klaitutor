"""Level ladder for one topic (policy ladder-v1). Deterministic; no model chooses a question, marks an answer or decides a level.

Topic exam: the topic's questions are grouped by Bloom level (L1 Remember … L6 Create) and asked level by level, at most
PER_LEVEL each. A level passes with at least two thirds right; the exam stops at the first level that does not pass.
Written answers (case/short without keywords) wait for a teacher's rubric mark, and the level waits with them.
After a stop: L1–L2 means re-read the topic's own notes; L3 and above means the topic's prerequisites (the missed questions'
`needs`, else the topic's direct prerequisites from the course map). The learner reads their notes and takes a prerequisite
check (auto-marked questions on those prerequisites); when it passes, the topic exam resumes at the level that stopped.
Levels passed earlier stay passed. A prerequisite with no questions is shown as "no check yet", never as a failure.
This is a study path: it awards no marks and declares no mastery."""
import math
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import diagnostic, graph, scoring
from app.models import Attempt, Item, Response

POLICY = "ladder-v1"
PER_LEVEL = 3
PER_PREREQ = 2
PASS_SHARE = 0.6  # a written answer counts as right at 60% of its rubric, where the course page's "Good" band starts
LEVEL = {1: "Remember", 2: "Understand", 3: "Apply", 4: "Analyse", 5: "Evaluate", 6: "Create"}


def need(n: int) -> int:
    return max(1, math.ceil(n * 2 / 3))


def written(it: Item) -> bool:
    return it.type in ("case", "assignment", "oral") or (it.type == "short" and not (it.scoring or {}).get("accept"))


def _items(db: Session, vid, node: str, with_written: bool) -> list[Item]:
    types = (*scoring.auto_types(), "short", "case") if with_written else scoring.auto_types()
    from app.gaps import example_ids
    shown = example_ids(db, vid, node)
    return [i for i in db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.knowledge_ids.contains([node]),
                                                     Item.type.in_(types), Item.mode.in_(("practice", "both")))) if i.id not in shown]


def _seen(db: Session, user_id, vid) -> set[str]:
    return {str(i) for i in db.scalars(select(Response.item_id).where(Response.user_id == user_id, Response.version_id == vid))}


def _pick(items: list[Item], seen: set[str], n: int) -> list[str]:
    items = sorted(items, key=lambda i: (written(i), str(i.id) in seen, i.difficulty, i.external_id))  # auto-marked first, fresh first
    return [str(i.id) for i in items[:n]]


def levels(db: Session, vid, node: str) -> dict[int, list[Item]]:
    out: dict[int, list[Item]] = {}
    for it in _items(db, vid, node, True):
        out.setdefault(int(it.btl), []).append(it)
    return dict(sorted(out.items()))


def history(db: Session, user_id, vid, node: str) -> list[Attempt]:
    return list(db.scalars(select(Attempt).where(Attempt.user_id == user_id, Attempt.version_id == vid, Attempt.kind == "ladder",
                                                 Attempt.target_node == node).order_by(Attempt.started_at)))


def passed_levels(db: Session, attempts: list[Attempt]) -> set[int]:
    out: set[int] = set()
    for a in attempts:
        if a.state.get("mode") == "topic" and a.status == "finished":
            out |= {r["btl"] for r in evaluate(db, a)["levels"] if r["status"] == "passed"}
    return out


def start_topic(db: Session, user_id, vid, node: str, done: set[int], return_to: dict | None = None) -> dict:
    lv = levels(db, vid, node)
    seen = _seen(db, user_id, vid)
    todo = [b for b in lv if b not in done]
    return {"policy": POLICY, "mode": "topic", "node": node, "levels": todo, "done": sorted(done), "i": 0, "asked": [], "answers": {},
            "plan": {str(b): _pick(lv[b], seen, PER_LEVEL) for b in todo}, "current": None, "return_to": return_to or {"node": node}}


def start_prereq(db: Session, user_id, vid, node: str, targets: list[str], return_to: dict | None = None) -> dict:
    seen = _seen(db, user_id, vid)
    plan = {t: _pick(_items(db, vid, t, False), seen, PER_PREREQ) for t in targets}
    order = [i for t in targets for i in plan[t]]
    return {"policy": POLICY, "mode": "prereq", "node": node, "targets": targets, "plan": plan, "order": order, "asked": [], "answers": {},
            "current": None, "return_to": return_to or {"node": node}}


def record(st: dict, item_id: str, correct: bool | None) -> None:
    st["answers"][item_id] = correct
    st["asked"].append(item_id)


def _level_status(ids: list[str], answers: dict) -> tuple[str, int, int]:
    got = [answers.get(i, "unanswered") for i in ids]
    right = sum(g is True for g in got)
    if "unanswered" in got:
        return "not_reached" if not any(g != "unanswered" for g in got) else "in_progress", right, len(ids)
    if right >= need(len(ids)):
        return "passed", right, len(ids)
    if None in got and right + got.count(None) >= need(len(ids)):
        return "pending", right, len(ids)  # a teacher's mark can still pass it
    return "failed", right, len(ids)


def advance(db: Session, st: dict, vid) -> dict:
    """Choose the next question, or none when the exam (or check) has stopped."""
    st["current"] = None
    if st["mode"] == "prereq":
        nxt = next((i for i in st["order"] if i not in st["asked"]), None)
        if nxt:
            node = next(t for t, ids in st["plan"].items() if nxt in ids)
            st["current"] = {"item_id": nxt, "node": node, "purpose": "ladder", "label": "Prerequisite check"}
        return st
    while st["i"] < len(st["levels"]):
        b = st["levels"][st["i"]]
        ids = st["plan"][str(b)]
        nxt = next((i for i in ids if i not in st["asked"]), None)
        if nxt:
            st["current"] = {"item_id": nxt, "node": st["node"], "purpose": "ladder", "label": f"Level {b}: {LEVEL.get(b, '')}", "btl": b}
            return st
        status, _, _ = _level_status(ids, st["answers"])
        if status != "passed":
            return st  # stop at the first level that did not pass (failed, or waiting for a teacher's mark)
        st["i"] += 1
    return st


def _answers(db: Session, a: Attempt) -> dict[str, bool | None]:
    """Answers as marked now: a teacher's mark on a written answer replaces the 'waiting' state."""
    out = dict(a.state.get("answers") or {})
    for r in db.scalars(select(Response).where(Response.attempt_id == a.id)):
        out[str(r.item_id)] = r.correct
    return out


def _prereqs_of(db: Session, vid, node: str) -> list[str]:
    return graph.prerequisites(diagnostic.edges(db, vid), node)


def evaluate(db: Session, a: Attempt) -> dict:
    """The result of a finished (or stopped) ladder attempt, recomputed from its responses and any teacher marks."""
    st, ans = a.state, _answers(db, a)
    if st.get("mode") == "prereq":
        rows = []
        for t in st["targets"]:
            ids = st["plan"].get(t) or []
            if not ids:
                rows.append({"node": t, "status": "no_questions", "right": 0, "total": 0})
                continue
            status, right, total = _level_status(ids, ans)
            rows.append({"node": t, "status": "failed" if status in ("not_reached", "in_progress") else status, "right": right, "total": total})
        weak = [r["node"] for r in rows if r["status"] == "failed"]
        return {"policy": POLICY, "mode": "prereq", "node": st["node"], "prerequisites": rows, "verdict": "revise" if weak else "ready", "revise": weak}
    rows, stop = [], None
    for b in st["levels"]:
        status, right, total = _level_status(st["plan"][str(b)], ans)
        if stop is not None:
            status = "not_reached"
        elif status != "passed":
            stop = b
        rows.append({"btl": b, "name": LEVEL.get(b, ""), "status": status, "right": right, "total": total})
    rows = [*({"btl": b, "name": LEVEL.get(b, ""), "status": "passed", "right": None, "total": None} for b in st.get("done", [])), *rows]
    rows.sort(key=lambda r: r["btl"])
    stopped = next((r for r in rows if r["status"] not in ("passed",)), None)
    if not rows:
        return {"policy": POLICY, "mode": "topic", "node": st["node"], "levels": [], "verdict": "no_questions", "stopped_at": None, "study": []}
    if stopped is None:
        verdict = "passed"
    elif stopped["status"] == "pending":
        verdict = "awaiting_marking"
    elif stopped["status"] in ("not_reached", "in_progress"):
        verdict = "continue"  # left early, or a teacher's mark passed the level it waited on
    else:
        verdict = "failed"
    study: list[dict] = []
    if verdict == "failed":
        b = stopped["btl"]
        study.append({"node": st["node"], "why": f"Re-read the notes: Level {b} ({LEVEL.get(b, '')}) was not reached yet"})
        if b >= 3:
            missed = [db.get(Item, uuid.UUID(i)) for i in st["plan"][str(b)] if ans.get(i) is False]
            needs = list(dict.fromkeys(n for it in missed if it for n in (it.scoring or {}).get("needs") or []))
            for n in needs or _prereqs_of(db, a.version_id, st["node"]):
                study.append({"node": n, "why": "Prerequisite: the missed questions build on it" if needs else "Prerequisite of this topic (course map)"})
    return {"policy": POLICY, "mode": "topic", "node": st["node"], "levels": rows, "verdict": verdict,
            "stopped_at": stopped["btl"] if stopped else None, "study": study}


def next_step(db: Session, user_id, vid, node: str) -> dict:
    """What the learner should do now on this topic, from the ladder attempts so far."""
    hist = history(db, user_id, vid, node)
    open_ = next((a for a in reversed(hist) if a.status == "in_progress"), None)
    topic = [a for a in hist if a.state.get("mode") == "topic" and a.status == "finished"]
    last = topic[-1] if topic else None
    res = evaluate(db, last) if last else None
    out = {"in_progress": {"id": str(open_.id), "mode": open_.state.get("mode")} if open_ else None, "last": res, "prereq": None}
    if res is None:
        return out | {"step": "start"}
    v = res["verdict"]
    if v in ("passed", "no_questions", "awaiting_marking", "continue"):
        return out | {"step": {"passed": "done", "no_questions": "no_questions", "awaiting_marking": "wait", "continue": "resume"}[v]}
    prereqs = [s["node"] for s in res["study"] if s["node"] != node]
    if not prereqs:
        return out | {"step": "revise_topic"}
    checks = [a for a in hist if a.state.get("mode") == "prereq" and a.status == "finished" and a.started_at > last.started_at]
    if not checks:
        if not any(_items(db, vid, t, False) for t in prereqs):
            return out | {"step": "read_prereqs", "targets": prereqs}  # nothing to check them with: read, then retake
        return out | {"step": "prereq_check", "targets": prereqs}
    pr = evaluate(db, checks[-1])
    out["prereq"] = pr
    return out | ({"step": "retake"} if pr["verdict"] == "ready" else {"step": "prereq_check", "targets": pr["revise"]})


if __name__ == "__main__":
    assert [need(n) for n in (1, 2, 3)] == [1, 2, 2]
    assert _level_status(["a", "b", "c"], {"a": True, "b": True, "c": False})[0] == "passed"
    assert _level_status(["a", "b", "c"], {"a": True, "b": False, "c": False})[0] == "failed"
    assert _level_status(["a", "b"], {"a": True, "b": None})[0] == "pending"
    assert _level_status(["a", "b"], {"a": False, "b": None})[0] == "failed"
    assert _level_status(["a"], {})[0] == "not_reached"
    print("ok")
