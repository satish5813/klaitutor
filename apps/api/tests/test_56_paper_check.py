"""The local SLM's question-paper check: the SLM solves each MCQ twice without the key; code flags a question only when both solves agree
on another option. Flags are release warnings for the admin, never blockers; only the local model is called, at no cost."""
import json

from sqlalchemy import func, select

from app import gateway, papercheck, release
from app.config import settings
from app.models import Item, ModelUsage
from tests.test_14_release import world


def test_slm_solves_and_code_flags_only_a_steady_disagreement(db, monkeypatch):
    _, _, v = world(db)
    monkeypatch.setattr(settings, "ai_mode", "live")
    monkeypatch.setattr(settings, "local_llm_model", "tiny")
    items = [i for i in db.scalars(select(Item).where(Item.version_id == v.id, Item.status != "rejected").order_by(Item.external_id))
             if papercheck.checkable(i)]
    assert len(items) >= 3
    key = {papercheck.prompt(i): papercheck.LETTERS[i.scoring["key"][0]] for i in items}
    other = lambda k: "B" if k == "A" else "A"  # noqa: E731
    bad, wobbly = papercheck.prompt(items[0]), papercheck.prompt(items[1])
    seen = []

    def fake(model, system, user, max_output, schema, temp):
        seen.append(user)
        user = user[user.index("Question: "):]  # drop the topic notes
        k = key[user]
        ans = other(k) if user == bad or (user == wobbly and temp == 0.0) else k  # items[1] disagrees once only: not flagged
        return json.dumps({"answer": ans, "why": "Because."}), {"input": 30, "output": 10}, f"local-{len(seen)}"
    monkeypatch.setattr(gateway, "_local", fake)
    before = release.release_check(db, v)

    assert papercheck.run(db, v.id) == {"checked": len(items), "flagged": 1, "failed": 0}
    assert papercheck.run(db, v.id)["checked"] == 0  # already checked at this revision
    assert papercheck.summary(db, v.id) == {"questions": len(items), "checked": len(items), "flagged": 1}
    assert all("Question: " in s and "solution" not in s.lower() for s in seen)  # the key and solution are never shown to the SLM

    after = release.release_check(db, v)
    assert after["blockers"] == before["blockers"]  # never blocks
    w = [x for x in after["warnings"] if x["code"] == "slm_flag"]
    assert len(w) == 1 and w[0]["id"] == str(items[0].id) and "the key is" in w[0]["detail"]
    assert db.scalar(select(func.count()).select_from(ModelUsage).where(ModelUsage.purpose == "paper_check", ModelUsage.provider == "local",
                                                                         ModelUsage.cost_paise == 0)) == len(items)

    items[0].revision += 1  # an edited question is checked again; the old flag no longer applies
    db.commit()
    assert papercheck.summary(db, v.id)["flagged"] == 0 and not papercheck.flags(db, v.id)


def test_no_local_model_means_no_check(db, monkeypatch):
    _, _, v = world(db)
    monkeypatch.setattr(settings, "local_llm_model", None)
    try:
        papercheck.run(db, v.id)
        raise AssertionError("ran without a local model")
    except SystemExit as e:
        assert "local model" in str(e)
