"""Student performance from topic practice (policy perf-v1). Fixed rules on first answers only, the same two-thirds bar as the practice
pyramid. A signal for staff about where to help; never a mark, a mastery decision or a judgement about a person."""
from collections import defaultdict

from app.gaps import STAGES

POLICY = "perf-v1"
GROUPS = {
    "needs_support": "Stopped at Easy or Medium in two or more topics, or in at least half of the topics practised",
    "strong": "Passed Hard in at least half of the topics practised and stopped at Easy or Medium in none",
    "on_track": "Practising, without the pattern of either group above",
    "not_started": "No practice answers yet",
}


def passes(answers: list[bool]) -> bool:
    return sum(answers) * 3 >= len(answers) * 2


def attempt_result(first: list[tuple[str, bool | None]]) -> dict:
    """first: (stage, correct) for the first answer to each question of one practice. Walks Easy → Medium → Hard and stops at the
    first stage not passed. passed = stages passed in a row (0-3); stopped_at = the stage not passed, or None (all passed or not reached)."""
    passed, stopped = 0, None
    for s in STAGES:
        marked = [c for st, c in first if st == s and c is not None]
        if not marked:
            break
        if not passes(marked):
            stopped = s
            break
        passed += 1
    return {"passed": passed, "stopped_at": stopped}


def topic_status(r: dict) -> str:
    if r["passed"] == 3:
        return "strong"
    if r["stopped_at"] in ("easy", "medium"):
        return "weak"
    return "developing"


def build(learners: dict, rows: list[dict], names: dict[str, str]) -> dict:
    """learners: {id: name}. rows: one per response, in time order: {learner, attempt, node, stage, item, correct, needs}."""
    by_attempt: dict = defaultdict(list)
    meta: dict = {}
    for r in rows:
        by_attempt[r["attempt"]].append(r)
        meta.setdefault(r["attempt"], (r["learner"], r["node"]))
    tries: dict = defaultdict(list)  # (learner, node) -> attempt results, oldest first
    first_ever: dict = {}  # (learner, item) -> (stage, correct): the first answer ever given to that question
    for aid, rs in by_attempt.items():
        seen: dict = {}
        for r in rs:
            seen.setdefault(r["item"], r)
            first_ever.setdefault((r["learner"], r["item"]), (r["stage"], r["correct"]))
        res = attempt_result([(r["stage"], r["correct"]) for r in seen.values()])
        missed = [n for r in seen.values() if r["correct"] is False and r["stage"] != "easy" for n in r["needs"]]
        if res["passed"] or res["stopped_at"]:
            tries[meta[aid]].append(res | {"missed": missed})
    out, topics = [], defaultdict(lambda: {"easy": 0, "medium": 0, "hard": 0, "passed_all": 0, "learners": 0, "weak": 0, "developing": 0, "strong": 0,
                                           "past_medium": 0})
    for uid, name in learners.items():
        mine = {node: ts for (u, node), ts in tries.items() if u == uid}
        rows_t, gaps = [], defaultdict(int)
        for node, ts in sorted(mine.items(), key=lambda x: names.get(x[0], x[0])):
            last, best_before = ts[-1], max((t["passed"] for t in ts[:-1]), default=None)
            st = topic_status(last)
            recovered = st != "weak" and any(t["stopped_at"] in ("easy", "medium") for t in ts[:-1])  # was weak earlier, is not now
            for n in last["missed"]:
                gaps[n] += 1
            rows_t.append({"node": node, "name": names.get(node, node), "status": st, "passed": last["passed"], "stopped_at": last["stopped_at"],
                           "attempts": len(ts), "earlier_best": best_before, "recovered": recovered})
            t = topics[node]
            t["learners"] += 1
            t[st] += 1
            t["past_medium"] += last["passed"] >= 2
            t[last["stopped_at"] or ("passed_all" if last["passed"] == 3 else "medium" if last["passed"] == 1 else "hard")] += 1
        acc = {s: [c for (u, _), (st, c) in first_ever.items() if u == uid and st == s and c is not None] for s in STAGES}
        weak = [x for x in rows_t if x["status"] == "weak"]
        strong = [x for x in rows_t if x["status"] == "strong"]
        n = len(rows_t)
        group = ("not_started" if not n else "needs_support" if len(weak) >= 2 or (weak and len(weak) * 2 >= n)
                 else "strong" if len(strong) * 2 >= n and not weak else "on_track")
        out.append({"id": str(uid), "name": name, "group": group, "topics_practised": n,
                    "funnel": {"easy": sum(x["passed"] >= 1 for x in rows_t), "medium": sum(x["passed"] >= 2 for x in rows_t),
                               "hard": sum(x["passed"] == 3 for x in rows_t)},
                    "first_answers": {s: {"right": sum(acc[s]), "total": len(acc[s])} for s in STAGES},
                    "weak": [x["name"] for x in weak], "strong": [x["name"] for x in strong],
                    "recovered": [x["name"] for x in rows_t if x["recovered"]],
                    "revise_first": [{"node": k, "name": names.get(k, k), "missed": v} for k, v in sorted(gaps.items(), key=lambda x: -x[1])][:5],
                    "topics": rows_t})
    order = list(GROUPS)
    out.sort(key=lambda x: (order.index(x["group"]), x["name"]))
    funnel = {k: sum(x["funnel"][k] for x in out) for k in STAGES}
    return {"policy": POLICY, "groups": [{"group": g, "rule": GROUPS[g], "count": sum(x["group"] == g for x in out)} for g in GROUPS],
            "funnel": {"practised": sum(x["topics_practised"] for x in out), **funnel}, "learners": out,
            "topics": sorted(({"node": k, "name": names.get(k, k), **v} for k, v in topics.items()), key=lambda t: -(t["easy"] + t["medium"]))}


MIN_FOR_VERDICT = 3  # ponytail: fixed; below this many students a topic shows counts but no verdict


def by_co(topics: list[dict], course_topics: list[dict], enrolled: int, signals: dict[str, dict]) -> list[dict]:
    """Every course topic grouped by CO in syllabus order, with how many students are weak, developing and strong (latest practice),
    how many have not practised it, and explicit "did not understand" signals (help presses, Ask Teacher questions, "did not help").
    verdict: understood (two thirds got past Medium), attention (a third or more weak), mixed, or too_few practised to say."""
    have = {t["node"]: t for t in topics}
    groups: dict = {}
    for ct in course_topics:
        t = have.get(ct["node"], {})
        n = t.get("learners", 0)
        verdict = ("too_few" if n < MIN_FOR_VERDICT else "understood" if t["past_medium"] * 3 >= n * 2
                   else "attention" if t["weak"] * 3 >= n else "mixed")
        row = {"node": ct["node"], "name": ct["name"], "week": ct.get("week"), "practised": n, "not_practised": max(0, enrolled - n),
               "weak": t.get("weak", 0), "developing": t.get("developing", 0), "strong": t.get("strong", 0),
               "understood_pct": round(t["past_medium"] * 100 / n) if n else None, "verdict": verdict,
               "signals": signals.get(ct["node"], {"help": 0, "doubts": 0, "not_helped": 0, "unclear": 0})}
        groups.setdefault(ct.get("co") or "Other", []).append(row)
    return [{"co": co, "topics": rows, "weak": sum(r["weak"] for r in rows), "strong": sum(r["strong"] for r in rows),
             "developing": sum(r["developing"] for r in rows)} for co, rows in groups.items()]


def practice_rows(db, offering_id, version_ids, user_ids) -> tuple[list[dict], dict[str, str]]:
    """One row per practice answer of these users in this offering, oldest first, in the shape build() reads; plus topic names."""
    from sqlalchemy import select

    from app import diagnostic, gaps
    from app.models import Attempt, Item, Response
    names: dict = {}
    pre: dict = {}
    for vid in version_ids:
        names |= diagnostic.names_for(db, vid)
        pre[vid] = diagnostic.edges(db, vid)
    atts = {a.id: a for a in db.scalars(select(Attempt).where(Attempt.offering_id == offering_id, Attempt.kind == "practice", Attempt.user_id.in_(user_ids)))}
    resp = list(db.scalars(select(Response).where(Response.attempt_id.in_(list(atts))).order_by(Response.created_at))) if atts else []
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_({r.item_id for r in resp})))} if resp else {}
    rows = []
    for r in resp:
        a, it = atts[r.attempt_id], items.get(r.item_id)
        node = a.target_node or (a.state or {}).get("node") or r.node_id
        if it is None or not node:
            continue
        needs = (it.scoring or {}).get("needs") or sorted(diagnostic.graph.prerequisites(pre.get(a.version_id, []), node))
        rows.append({"learner": r.user_id, "attempt": a.id, "node": node, "item": r.item_id, "stage": gaps.stage(it.difficulty),
                     "correct": r.correct, "needs": needs})
    return rows, names
