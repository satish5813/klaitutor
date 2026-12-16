"""Game layer on real evidence (policy game-v1). Deterministic; a model never awards anything and nothing here changes a mark.

XP: 10 for each new correct answer (5 if a hint was used), 50 for each Easy/Medium/Hard step passed on a topic. Repeats of the
same question with the same values earn nothing, and answers in timed tests are left out so a result is never hinted at before
release. Levels follow fixed XP thresholds. Badges are plain facts about what the learner has done. The daily quest is
"answer a few questions today"."""
from datetime import timedelta

LEVELS = [(0, "Starter"), (100, "Explorer"), (250, "Builder"), (500, "Analyst"), (900, "Strategist"), (1500, "Pro"), (2400, "Champion")]
STEP_XP = 50
DAILY_GOAL = 5


def answer_xp(correct: bool | None, hinted: bool, repeat: bool) -> int:
    return 0 if repeat or not correct else 5 if hinted else 10


def level(xp: int) -> dict:
    i = max(n for n, (at, _) in enumerate(LEVELS) if xp >= at)
    nxt = LEVELS[i + 1][0] if i + 1 < len(LEVELS) else None
    return {"level": i + 1, "name": LEVELS[i][1], "xp": xp, "from": LEVELS[i][0], "next_at": nxt,
            "percent": 100 if nxt is None else round(100 * (xp - LEVELS[i][0]) / (nxt - LEVELS[i][0]))}


def best_streak(days: set) -> int:
    best = run = 0
    for d in sorted(days):
        run = run + 1 if d - timedelta(days=1) in days else 1
        best = max(best, run)
    return best


BADGES = [
    ("first_answer", "First right answer", "Answer one question correctly", "correct", 1),
    ("ten_right", "Ten right", "10 correct answers", "correct", 10),
    ("fifty_right", "Fifty right", "50 correct answers", "correct", 50),
    ("first_step", "First step up", "Pass an Easy, Medium or Hard step on any topic", "steps", 1),
    ("five_steps", "Climber", "Pass 5 steps across your topics", "steps", 5),
    ("topic_hard", "Topic mastered", "Pass Easy, Medium and Hard on one topic", "mastered", 1),
    ("week_done", "Week done", "Finish every topic in a week past Medium", "weeks", 1),
    ("streak_3", "3-day streak", "Practise three days in a row", "best_streak", 3),
    ("streak_7", "7-day streak", "Practise seven days in a row", "best_streak", 7),
    ("quiz_done", "Quiz taker", "Finish a quiz", "quizzes", 1),
]


def summary(*, points: int, correct: int, steps: int, mastered: int, weeks: int, best: int, quizzes: int, today: int) -> dict:
    xp = points + STEP_XP * steps
    facts = {"correct": correct, "steps": steps, "mastered": mastered, "weeks": weeks, "best_streak": best, "quizzes": quizzes}
    return {"policy": "game-v1", **level(xp), "quest": {"goal": DAILY_GOAL, "done": min(today, DAILY_GOAL), "complete": today >= DAILY_GOAL},
            "badges": [{"key": k, "name": n, "how": h, "earned": facts[f] >= need, "progress": min(facts[f], need), "need": need}
                       for k, n, h, f, need in BADGES]}


if __name__ == "__main__":
    assert answer_xp(True, False, False) == 10 and answer_xp(True, True, False) == 5
    assert answer_xp(True, False, True) == 0 and answer_xp(False, False, False) == 0
    assert level(0)["name"] == "Starter" and level(100)["level"] == 2 and level(99)["percent"] == 99 and level(5000)["percent"] == 100
    from datetime import date
    d = date(2026, 12, 1)
    assert best_streak({d, d + timedelta(days=1), d + timedelta(days=2), d + timedelta(days=5)}) == 3 and best_streak(set()) == 0
    s = summary(points=120, correct=12, steps=2, mastered=0, weeks=0, best=3, quizzes=0, today=7)
    assert s["xp"] == 220 and s["name"] == "Explorer" and s["quest"] == {"goal": 5, "done": 5, "complete": True}
    got = {b["key"] for b in s["badges"] if b["earned"]}
    assert got == {"first_answer", "ten_right", "first_step", "streak_3"}, got
    print("game policy ok")
