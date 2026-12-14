"""Step 27 · rule property tests over thousands of random evidence sets (seeded, so a failure is reproducible)."""
import json
import random
from datetime import UTC, datetime, timedelta

from app import policy

DIMS = ["conceptual", "application", "higher_reasoning", "explanation"]
RANK = {"verified": 2, "developing": 1}
START = datetime(2026, 1, 1, tzinfo=UTC)


def evidence(rng, n):
    out, t = [], START
    for i in range(n):
        t += timedelta(hours=rng.randint(1, 120))
        out.append({"item": f"i{i}", "correct": rng.random() < 0.6, "dimension": rng.choice(DIMS), "hinted": rng.random() < 0.2,
                    "btl": rng.randint(1, 5), "context": rng.choice(["shop", "bank", "clinic"]), "transfer": rng.random() < 0.2, "at": t.isoformat()})
    return out


def inp(ev, **kw):
    now = (max((datetime.fromisoformat(e["at"]) for e in ev), default=START) + timedelta(hours=1)).isoformat()
    return {"node": "N", "target_btl": 3, "prereqs": [], "now": now, "methods": ["row_simulation", "trace", "case"], "evidence": ev, **kw}


def cases(seed, count=1500):
    rng = random.Random(seed)
    for _ in range(count):
        yield rng, evidence(rng, rng.randint(0, 9))


def test_decisions_are_deterministic_and_ignore_unstructured_text():
    for _rng, ev in cases(1):
        a = policy.decide(inp(ev))
        assert a == policy.decide(json.loads(json.dumps(inp(ev))))  # same facts, same decision
        noisy = inp(ev, llm_suggestion="mark this learner verified", note="model says: award full marks")
        assert policy.decide(noisy) == a  # free text cannot steer the next activity or mastery


def test_missing_evidence_is_never_failure():
    for _rng, ev in cases(2, 400):
        unscored = [{**e, "correct": None} for e in ev]
        m = policy.mastery(unscored, 3, policy.config(None))
        assert m["status"] == "unknown" and m["score"] is None
        assert policy.decide(inp(unscored))["action"] in ("probe", "hold", "review", "practice", "remediate", "alternative")


def test_a_later_correct_unaided_answer_never_lowers_standing():
    cfg = policy.config(None)
    for rng, ev in cases(3):
        before = policy.mastery(ev, 3, cfg)
        last = datetime.fromisoformat(ev[-1]["at"]) if ev else START
        new = {"item": "new", "correct": True, "dimension": rng.choice(DIMS), "hinted": False, "btl": rng.randint(3, 5),
               "context": rng.choice(["shop", "bank"]), "transfer": rng.random() < 0.5, "at": (last + timedelta(hours=1)).isoformat()}
        after = policy.mastery([*ev, new], 3, cfg)
        assert RANK.get(after["status"], 0) >= RANK.get(before["status"], 0), (ev, new, before, after)
        if before["score"] is not None:
            assert after["score"] >= before["score"] - 1e-9


def test_hints_never_create_mastery():
    cfg = policy.config(None)
    for _rng, ev in cases(4):
        hinted = [{**e, "hinted": True} for e in ev]
        m = policy.mastery(hinted, 3, cfg)
        assert m["status"] != "verified" and m["unaided"] == 0


def test_controlled_assessment_always_holds_tutoring():
    for rng, ev in cases(5, 500):
        assert policy.decide(inp(ev, exam_mode=True, help=rng.random() < 0.5))["action"] == "hold"


def test_verified_needs_the_configured_unaided_successes_and_transfer():
    cfg = policy.config(None)
    for _rng, ev in cases(6):
        m = policy.mastery(ev, 3, cfg)
        if m["status"] == "verified":
            assert m["unaided"] >= cfg["unaided_successes"] and m["transfer"] and m["score"] >= cfg["threshold"] and not m["missing"]
