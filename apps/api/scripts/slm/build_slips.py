"""Training examples for 'Why do I get these wrong?' from slips that 3 or more different learners made. Class level only: no learner id or name is read
into the example, the target is written from the course's own text (the known slip, the item's solution), and a slip with fewer learners is skipped.
Writes var/slm/data/slips.jsonl; it is merged into train.jsonl by hand before the next run.
Run from apps/api: SLM_VERSION_ID=<version> PYTHONPATH=. uv run python scripts/slm/build_slips.py"""
import json
import os

from sqlalchemy import func, select

from app import gateway, mistakes
from app.db import SessionLocal
from app.models import Attempt, Item, Response

VID, MIN_LEARNERS, PER = os.environ["SLM_VERSION_ID"], 3, 4
rows = []
with SessionLocal() as db:
    names, slips = mistakes.lookups(db, VID)
    q = select(Response.tag).join(Attempt, Attempt.id == Response.attempt_id).where(
        Response.version_id == VID, Response.correct.is_(False), Response.repeat.is_(False), Response.tag.is_not(None), Attempt.kind != "exam"
    ).group_by(Response.tag).having(func.count(func.distinct(Response.user_id)) >= MIN_LEARNERS)
    for tag in db.scalars(q):
        got = db.execute(select(Response, Item).join(Item, Item.id == Response.item_id).join(Attempt, Attempt.id == Response.attempt_id).where(
            Response.version_id == VID, Response.tag == tag, Response.correct.is_(False), Response.repeat.is_(False), Attempt.kind != "exam"
        ).order_by(Response.created_at.desc())).all()
        seen, pick = set(), []
        for r, it in got:  # one answer per learner, so no one learner's habit is the example
            if r.user_id not in seen and len(pick) < PER:
                seen.add(r.user_id)
                pick.append(mistakes.fact(r, it, names, slips, len(pick) + 1))
        if len(pick) < MIN_LEARNERS or not slips.get(tag):
            continue
        why = next((e["why"] for e in pick if e["why"]), "This is a common mix-up in this topic.")
        topic = names.get(pick[0]["node"], pick[0]["node"])
        out = {"summary": f"These answers show the same slip: {slips[tag]}.", "citations": [e["id"] for e in pick],
               "patterns": [{"what": slips[tag], "why": why, "tip": f"Re-read the notes on {topic}, then try one more question on it.",
                             "citations": [e["id"] for e in pick]}]}
        sysm, user = gateway.build_prompt("mistakes", {"learner": "this learner", "answers": len(pick)}, [{"id": e["id"], "text": e["text"]} for e in pick])
        rows.append({"messages": [{"role": "system", "content": sysm}, {"role": "user", "content": user},
                                  {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)}]})
with open("var/slm/data/slips.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(len(rows), "class-level slip examples")
