"""Step 11 · slide studio: layout QA, export from one JSON, Telugu, one-slide regeneration, roles."""
from sqlalchemy import select

from app import slides
from app.config import settings
from app.content.seed import seed_content
from app.models import Asset, CourseVersion
from tests import factory as f
from tests.conftest import as_user

API = "/api/v1"


def world(db, status="draft"):
    t = f.tenant(db)
    o = f.offering(db, t)
    v = db.get(CourseVersion, o.current_version_id)
    v.status = status
    seed_content(db, v)
    f.user(db, t, "admin@a.example.org", "admin")
    f.user(db, t, "fac@a.example.org", "faculty")
    f.user(db, t, "aud@a.example.org", "auditor")
    f.enroll(db, f.user(db, t, "stu@a.example.org"), o)
    db.commit()
    return v


def slide(db, v, key):
    return db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == key))


def test_sample_deck_renders_without_layout_errors_and_text_stays_text(db):
    v = world(db)
    adm = as_user("admin@a.example.org")
    decks = {d["deck"]: d for d in adm.get(f"{API}/versions/{v.id}/decks").json()}
    assert decks["W3.1:en"]["slides"] == 10 and decks["W3.1:en"]["errors"] == 0
    assert decks["W3.1:te"]["language"] == "te" and decks["W3.1:te"]["errors"] == 0
    first = slide(db, v, "slide:W3.1:en:01")
    deck = adm.get(f"{API}/assets/{first.id}/export").json()
    assert len(deck["slides"]) == 10 and deck["is_demo"] is True
    fams = {s["layoutId"] for s in [a.content for a in db.scalars(select(Asset).where(Asset.kind == "slide", Asset.version_id == v.id))]}
    assert set(slides.FAMILIES) == fams  # all eight layout families are exercised
    for s in deck["slides"]:
        assert s["notes"], s["n"]
        for el in s["elements"]:
            assert 0 <= el["x"] and el["x"] + el["w"] <= slides.W + 1e-6 and el["y"] + el["h"] <= slides.H + 1e-6
            if el["kind"] != "image":
                assert el["font"] >= slides.MIN_FONT["meta"]
                assert any(k in el for k in ("text", "items", "rows"))  # live text, never a picture of text


def test_telugu_preview_keeps_script_and_fits(db):
    v = world(db)
    te = slide(db, v, "slide:W3.1:te:01")
    r = as_user("admin@a.example.org").get(f"{API}/assets/{te.id}/preview").json()
    assert not slides.errors(r["layout"])
    assert any("నేర్చుకుంటారు" in (e.get("text") or "") for e in r["layout"]["elements"])
    assert r["tts"]["script"] and r["asset"]["status"] == "needs_review"


def test_qa_fails_on_clipping_collision_broken_media_and_small_text(db):
    v = world(db)
    adm = as_user("admin@a.example.org")
    s9 = slide(db, v, "slide:W3.1:en:09")
    long = {**s9.content, "blocks": ["Fan-out repeats the left row once for every matching right row " * 12] * 6}
    assert adm.put(f"{API}/assets/{s9.id}", json={"content": long}).status_code == 200
    r = adm.get(f"{API}/assets/{s9.id}/export")
    assert r.status_code == 422 and r.json()["error"]["code"] == "slide_qa_failed"
    assert {"clipping"} <= {i["code"] for x in r.json()["error"]["details"]["slides"] for i in x["issues"]}
    img = {**s9.content, "image": {"asset_key": "image:not-approved", "alt": ""}}
    codes = {i["code"] for i in slides.layout(img)["issues"]}
    assert {"broken_media", "missing_alt"} <= codes
    assert "collision" in {i["code"] for i in slides.layout({**slide(db, v, "slide:W3.1:en:02").content, "image": {"asset_key": "x", "alt": "y"}})["issues"]}
    small = slides.fit({"role": "body", "kind": "text", "text": "x", "x": 0, "y": 0, "w": 5, "h": 1, "font": 9})[1]
    assert small and small[0]["code"] == "small_text"


def test_regenerate_one_slide_marks_only_its_tts_stale(db, monkeypatch):
    v = world(db)
    fac = as_user("fac@a.example.org")
    s4 = slide(db, v, "slide:W3.1:en:04")
    r = fac.post(f"{API}/assets/{s4.id}/regenerate")
    assert r.status_code == 503 and r.json()["error"]["code"] == "ai_unavailable"  # AI off by default: edit text instead
    monkeypatch.setattr(settings, "ai_mode", "fixture")
    r = fac.post(f"{API}/assets/{s4.id}/regenerate")
    assert r.status_code == 200, r.text
    assert r.json()["invalidated"] == ["tts:W3.1:en:04"]
    db.expire_all()
    assert slide(db, v, "slide:W3.1:en:04").current_no == 2 and slide(db, v, "slide:W3.1:en:04").content["n"] == 4
    assert slide(db, v, "slide:W3.1:en:05").current_no == 1 and slide(db, v, "tts:W3.1:en:05").status == "approved"


def test_studio_role_boundaries_and_frozen_release(db):
    v = world(db, status="published")
    s1 = slide(db, v, "slide:W3.1:en:01")
    stu = as_user("stu@a.example.org")
    assert stu.get(f"{API}/assets/{s1.id}/preview").status_code == 403
    assert stu.get(f"{API}/assets/{s1.id}/export").status_code == 403
    aud = as_user("aud@a.example.org")
    assert aud.get(f"{API}/assets/{s1.id}/preview").status_code == 200
    assert aud.post(f"{API}/assets/{s1.id}/regenerate").status_code == 403
    assert as_user("fac@a.example.org").post(f"{API}/assets/{s1.id}/regenerate").json()["error"]["code"] == "version_frozen"
    lesson = slide(db, v, "lesson:W3.1:standard:en")
    assert as_user("admin@a.example.org").get(f"{API}/assets/{lesson.id}/preview").json()["error"]["code"] == "not_a_slide"
