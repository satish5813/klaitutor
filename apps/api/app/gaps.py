"""Topic quiz report (policy gaps-v1). Deterministic: no model reads answers or decides anything here.

Questions are staged by difficulty (1-2 easy, 3 medium, 4-5 hard). Each question may name, in scoring.needs, the prerequisite
topics it relies on. Only the first answer to each question counts, so hints during practice do not hide a gap. The report is
a study suggestion for the learner, never a mark or a mastery decision."""

POLICY = "gaps-v1"
STAGES = ("easy", "medium", "hard")
MESSAGES = {
    "not_started": "No answers yet.",
    "ready": "All right, including the hard questions. You are ready for the next topic.",
    "core": "Some basic questions were missed. Go back to this topic's notes and the worked example before anything else.",
    "prerequisites": "The basics are fine, but the harder questions show gaps in earlier topics. Revise these first, then try the hard questions again.",
    "practice": "The basics are fine. The harder questions need more practice: work through the worked example again and retry.",
}


def stage(difficulty: int | None) -> str:
    d = int(difficulty or 2)
    return "easy" if d <= 2 else "medium" if d == 3 else "hard"


def report(rows: list[dict], names: dict[str, str], stopped_at: str | None = None) -> dict:
    """rows: one per question asked, {difficulty, correct (first answer: True, False or None), needs: [node ids]}."""
    stages = []
    for s in STAGES:
        mine = [r for r in rows if stage(r.get("difficulty")) == s]
        stages.append({"stage": s, "right": sum(r.get("correct") is True for r in mine), "total": len(mine)})
    missed: dict[str, int] = {}
    for r in rows:
        if r.get("correct") is False and stage(r.get("difficulty")) != "easy":
            for n in r.get("needs") or []:
                missed[n] = missed.get(n, 0) + 1
    gaps = [{"node": n, "name": names.get(n, n), "missed": c} for n, c in sorted(missed.items(), key=lambda x: (-x[1], names.get(x[0], x[0])))]
    easy = stages[0]
    if not any(r.get("correct") is not None for r in rows):
        verdict = "not_started"
    elif easy["total"] and easy["right"] * 3 < easy["total"] * 2:  # fewer than two thirds of the easy ones
        verdict = "core"
    elif gaps:
        verdict = "prerequisites"
    elif any(r.get("correct") is False for r in rows):
        verdict = "practice"
    else:
        verdict = "ready"
    msg = MESSAGES[verdict]
    if stopped_at:
        msg = f"Stopped at the {stopped_at} questions: fewer than two thirds right. " + msg
    return {"policy": POLICY, "stages": stages, "gaps": gaps, "verdict": verdict, "message": msg, "stopped_at": stopped_at}


if __name__ == "__main__":  # smallest check of the rules
    n = {"P1": "Hypothesis tests", "P2": "Regression"}
    base = [{"difficulty": 1, "correct": True}, {"difficulty": 2, "correct": True}, {"difficulty": 3, "correct": True}]
    assert report([*base, {"difficulty": 4, "correct": True, "needs": ["P1"]}], n)["verdict"] == "ready"
    r = report([*base, {"difficulty": 4, "correct": False, "needs": ["P1"]}, {"difficulty": 5, "correct": False, "needs": ["P1", "P2"]}], n)
    assert r["verdict"] == "prerequisites" and r["gaps"][0] == {"node": "P1", "name": "Hypothesis tests", "missed": 2}
    weak = [{"difficulty": 1, "correct": False}, {"difficulty": 2, "correct": False}, {"difficulty": 4, "correct": False, "needs": ["P2"]}]
    assert report(weak, n)["verdict"] == "core"
    print("ok")


def worked_examples(items: list) -> dict:
    """The notes show one Easy and one Hard multiple-choice question as worked examples (try it, then open the answer). Fixed rule: the
    last by external id among the topic's approved practice MCQs of that stage, and only when enough stay for practice (4 Easy / 3 Hard),
    so practice, checks, the topic exam and revision leave them out. Pass every approved item of one topic."""
    out = {}
    for s, need in (("easy", 4), ("hard", 3)):
        pool = sorted((i for i in items if i.type == "mcq" and i.status == "approved" and i.mode in ("practice", "both") and stage(i.difficulty) == s),
                      key=lambda i: i.external_id)
        if len(pool) >= need:
            out[s] = pool[-1]
    return out


def example_ids(db, vid, node: str) -> set:
    """Ids of the topic's worked-example questions, to keep them out of anything a learner is assessed on."""
    from sqlalchemy import select

    from app.models import Item
    items = db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.knowledge_ids.contains([node])))
    return {i.id for i in worked_examples(list(items)).values()}
