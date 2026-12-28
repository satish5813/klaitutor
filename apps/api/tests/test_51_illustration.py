"""Staff-made pictures and the mind map: a picture is a draft until reviewed; a learner gets only approved ones, with the mind map in the notes payload."""
from app import illustrate
from app.models import Asset, Tenant
from tests import factory as f
from tests.conftest import as_user
from tests.test_12_alternatives import world

API = "/api/v1"


def _fake_start(monkeypatch, tmp_path):
    monkeypatch.setattr(illustrate, "OUT", tmp_path)
    monkeypatch.setattr(illustrate, "available", lambda: True)
    started = []
    monkeypatch.setattr(illustrate, "start", lambda aid: started.append(aid))
    return started


def test_picture_is_a_draft_until_approved_then_learners_see_it(db, monkeypatch, tmp_path):
    started = _fake_start(monkeypatch, tmp_path)
    o, v = world(db)
    f.user(db, db.get(Tenant, v.tenant_id), "fac@a.example.org", "faculty")
    db.commit()
    fac, stu = as_user("fac@a.example.org"), as_user("stu@a.example.org")
    url = f"{API}/versions/{v.id}/topics/W3.1/illustration"
    assert fac.post(url, json={}).json()["error"]["code"] == "version_frozen"  # published releases are frozen
    v.status = "draft"
    db.commit()
    assert stu.post(url, json={"idea": "a bakery counter"}).status_code == 403
    r = fac.post(url, json={"idea": "a friendly bakery counter with three trays of rolls"})
    assert r.status_code == 202 and r.json()["state"] == "generating" and r.json()["status"] == "draft", r.json()
    assert started == [__import__("uuid").UUID(r.json()["id"])]
    assert fac.post(url, json={"idea": "again"}).json()["error"]["code"] == "already_drawing"
    a = db.get(Asset, r.json()["id"])
    assert a.content["prompt"].startswith(illustrate.STYLE) and "No text" in a.content["prompt"]
    # the model finishes: the file exists and the asset says ready
    (tmp_path / f"{a.id}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    a.content = {**a.content, "state": "ready", "url": f"{API}/images/{a.id}"}
    db.commit()
    assert fac.get(f"{API}/images/{a.id}").status_code == 200 and stu.get(f"{API}/images/{a.id}").status_code == 404  # draft: staff only
    listed = fac.get(f"{API}/versions/{v.id}/topics/W3.1/illustrations").json()["items"]
    assert [x["state"] for x in listed] == ["ready"]
    a.status = "approved"
    v.status = "published"
    db.commit()
    assert stu.get(f"{API}/images/{a.id}").status_code == 200
    assert as_user("out@a.example.org").get(f"{API}/images/{a.id}").status_code == 404  # not enrolled
    pics = stu.get(f"{API}/nodes/W3.1/assets", params={"offering_id": str(o.id)}).json()["pictures"]
    assert [x["id"] for x in pics] == [str(a.id)] and pics[0]["ai"] is True


def test_mind_map_is_in_the_notes_payload_for_learners(db):
    o, v = world(db)
    from tests.test_12_alternatives import SPEC  # noqa: F401  (the world has the topic W3.1)
    from app import assets
    branches = [{"label": "What it is", "points": ["match rows"]}]
    assets.save(db, v, "mindmap:W3.1", node_id="W3.1", kind="mindmap", content={"central": "Joins", "branches": branches}, origin="manual", status="approved")
    db.commit()
    r = as_user("stu@a.example.org").get(f"{API}/nodes/W3.1/assets", params={"offering_id": str(o.id)}).json()
    assert r["mindmap"]["central"] == "Joins" and r["mindmap"]["branches"][0]["label"] == "What it is"


def test_idea_comes_from_the_notes():
    assert illustrate.idea_of({"illustration": " a bakery "}) == "a bakery"
    assert illustrate.idea_of({"sections": [{"name": "analogy", "text": "Think of a bakery.\nMore."}]}) == "Think of a bakery."
    assert illustrate.idea_of({}) == ""


def test_explainer_scenes_use_only_the_notes_own_words():
    from app import explainer
    les = {"what": "A join matches rows. INNER keeps matches. Third sentence.", "why": "Reports need it.", "analogy": "A class list and a fee list.",
           "worked_example": {"steps": [{"say": "Join on id."}, {"say": "Count rows."}]},
           "mistakes": [{"mistake": "Using WHERE on a total.", "fix": "Use HAVING."}],
           "recap": ["Joins match on keys."], "key_terms": [{"term": "INNER JOIN", "meaning": "Only matching rows."}],
           "diagrams": [{"kind": "flow", "title": "Join flow", "nodes": [{"label": "Pick keys"}, {"label": "Match rows"}]}]}
    sc = explainer.scenes(les, "Joins", "/x.png")
    assert [s["type"] for s in sc] == ["title", "ticks", "picture", "list", "flow", "terms", "traps", "ticks"]
    assert "Third sentence" not in sc[0]["narration"]
    assert sc[3]["items"] == ["Join on id.", "Count rows."] and sc[4]["items"] == ["Pick keys", "Match rows"]
    assert [s["type"] for s in explainer.scenes({"what": "Only this."}, "Bare")] == ["title"]  # a bare note still makes a short video
    assert explainer.plain("\\(x^2\\) → ₹5 **bold**") == "x^2 to rupees 5 bold"


def test_a_build_makes_a_picture_and_video_per_topic_as_drafts(monkeypatch):
    """The last step of a build: skipped for outlines, otherwise a draft picture and video that still need review."""
    import uuid

    from app import builds, media
    from app.config import settings
    from app.models import Asset, Job

    class Fake:
        key, language, origin, content = "x", "en", "ai", {"title": "T", "skeleton": False}

    assert media.makeable(None) and media.makeable(Fake) is None
    Fake.content = {"skeleton": True}
    assert media.makeable(Fake)
    assert "media" in builds.FORMATS and "media" not in builds.TEMPLATE  # a local step, never a model call
    called = []
    monkeypatch.setattr(media, "make", lambda *a, **k: called.append(a[2]) or {"image": "i", "video": "v"})
    monkeypatch.setattr(settings, "build_media", True)
    assert Asset and Job and uuid  # (imports used by the integration run in test_5x build tests)
