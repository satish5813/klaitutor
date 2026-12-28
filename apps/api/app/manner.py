"""How a learner answers, described from their own scored answers (policy manner-v1).

Plain counts and fixed rules only. It says what the answers show (hints, repeats, error patterns, which thinking level is
harder); it never guesses feelings or intent, never changes a mark, never penalises, and a model is not involved. Shown to the
learner about themselves, and to teachers only as class totals."""
from collections import Counter
from datetime import UTC, timedelta

IST = timedelta(hours=5, minutes=30)


def ist_date(at):
    """The India date of a stored time. The database may hand back times in its own zone, so go through UTC first."""
    return (at.astimezone(UTC) + IST).date()

LEVELS = ["", "Remember", "Understand", "Apply", "Analyse", "Evaluate", "Create"]
MIN_ANSWERS = 10   # fewer answers than this and we say so instead of drawing conclusions
MIN_GROUP = 3      # a class summary needs at least this many learners, so no one can be picked out


def rows_for(db, vid, user_ids=None, user_id=None) -> dict:
    """Scored practice and quiz answers by learner (timed-test answers are left out so a result is never hinted at)."""
    from sqlalchemy import select

    from app.models import Attempt, Response
    q = (select(Response.user_id, Response.correct, Response.hinted, Response.repeat, Response.tag, Response.btl, Response.created_at)
         .join(Attempt, Attempt.id == Response.attempt_id).where(Response.version_id == vid, Attempt.kind != "exam", Response.correct.is_not(None)))
    if user_id is not None:
        q = q.where(Response.user_id == user_id)
    elif user_ids is not None:
        q = q.where(Response.user_id.in_(user_ids))
    out: dict = {}
    for u, *r in db.execute(q):
        out.setdefault(u, []).append(tuple(r))
    return out


def label(tag: str) -> str:
    return tag.replace("_", " ").replace("-", " ").strip().capitalize()


def summarize(rows: list[tuple], today) -> dict:
    """rows: (correct, hinted, repeat, tag, btl, created_at) for scored answers (correct is not None)."""
    new = [r for r in rows if not r[2]]
    n = len(new)
    right = sum(bool(r[0]) for r in new)
    hinted = [r for r in new if r[1]]
    plain = [r for r in new if not r[1]]
    by_btl = {}
    for b in sorted({r[4] for r in new if r[4]}):
        ys = [r for r in new if r[4] == b]
        by_btl[b] = {"level": LEVELS[b] if b < len(LEVELS) else str(b), "answers": len(ys), "percent": round(100 * sum(bool(y[0]) for y in ys) / len(ys))}
    errors = Counter(r[3] for r in new if not r[0] and r[3])
    days = {ist_date(r[5]) for r in new if (today - ist_date(r[5])).days < 14}
    out = {"policy": "manner-v1", "answers": n, "accuracy": round(100 * right / n) if n else None,
           "hint_rate": round(100 * len(hinted) / n) if n else None,
           "right_with_hint": round(100 * sum(bool(r[0]) for r in hinted) / len(hinted)) if hinted else None,
           "right_without_hint": round(100 * sum(bool(r[0]) for r in plain) / len(plain)) if plain else None,
           "repeats": sum(bool(r[2]) for r in rows), "active_days_14": len(days), "by_level": list(by_btl.values()),
           "errors": [{"pattern": label(t), "count": c} for t, c in errors.most_common(3)], "enough": n >= MIN_ANSWERS}
    out["tips"] = tips(out) if out["enough"] else []
    return out


def tips(m: dict) -> list[dict]:
    """A few plain suggestions from fixed rules. Each says what it saw, so the learner can judge it."""
    t = []
    if m["hint_rate"] >= 40:
        t.append({"key": "hints", "saw": f"You opened a hint on {m['hint_rate']}% of your answers.",
                  "try": "Give each question one attempt before the hint. A right answer without a hint earns 10 XP, with a hint 5."})
    lv = [x for x in m["by_level"] if x["answers"] >= 5]
    if len(lv) >= 2:
        hi, lo = max(lv, key=lambda x: x["percent"]), min(lv, key=lambda x: x["percent"])
        if hi["percent"] - lo["percent"] >= 25:
            t.append({"key": "level", "saw": f"{hi['level']} questions go well ({hi['percent']}%); {lo['level']} questions are harder ({lo['percent']}%).",
                      "try": f"Spend your next practice on {lo['level']} questions, and read the worked example in the notes first."})
    if m["errors"] and m["accuracy"] < 70:
        e = m["errors"][0]
        t.append({"key": "errors", "saw": f"Your most common slip is “{e['pattern']}” ({e['count']} times).",
                  "try": "Open the notes' common-traps part for that topic, then try an Easy question again."})
    if m["active_days_14"] <= 2:
        t.append({"key": "rhythm", "saw": f"You practised on {m['active_days_14']} of the last 14 days.",
                  "try": "Short sessions on more days stick better than one long one: aim for the daily quest."})
    if not t and m["accuracy"] >= 80:
        t.append({"key": "steady", "saw": f"{m['accuracy']}% of your answers are right.", "try": "Move up a level: try the Hard step on a topic you finished."})
    return t[:3]


def class_summary(by_learner: dict, today) -> dict:
    """Class totals only, and only when enough learners took part to keep anyone anonymous."""
    if len(by_learner) < MIN_GROUP:
        return {"learners": len(by_learner), "shown": False, "note": f"Class totals appear once {MIN_GROUP} learners have answered."}
    return {"learners": len(by_learner), "shown": True, **summarize([r for rows in by_learner.values() for r in rows], today)}


if __name__ == "__main__":
    from datetime import UTC, date, datetime
    now = datetime(2026, 12, 16, 6, tzinfo=UTC)
    rows = [(i % 3 != 0, i % 2 == 0, False, "null_vs_zero" if i % 3 == 0 else None, 2 if i < 6 else 3, now) for i in range(12)]
    m = summarize(rows, date(2026, 12, 16))
    assert m["answers"] == 12 and m["enough"] and m["hint_rate"] == 50 and m["active_days_14"] == 1
    assert {t["key"] for t in m["tips"]} >= {"hints"} and len(m["tips"]) <= 3
    assert summarize(rows[:4], date(2026, 12, 16))["tips"] == []  # too few answers: no conclusions
    assert class_summary({"a": rows, "b": rows}, date(2026, 12, 16))["shown"] is False
    assert class_summary({"a": rows, "b": rows, "c": rows}, date(2026, 12, 16))["shown"] is True
    print("manner policy ok")
