"""The concept map is built only from the notes' own words, and untrusted notes cannot break out of a Mermaid label."""
from app import concept

NOTES = {"title": 'Variables <img src=x onerror=alert(1)> "q"',
         "target": "Store a value. Then more.", "why": "Because `x` matters. Second sentence.",
         "key_terms": [{"term": "Assignment", "meaning": "name = value [puts] {a} value | here."}],
         "recap": ["One.", "Two."],
         "worked_example": {"steps": [{"say": "Update it.", "calc": "revenue = revenue * 1.25", "result": "revenue is 150"}]},
         "mistakes": [{"mistake": "Using a name early.", "fix": "Assign first, e.g. x = 1."}]}


def test_labels_hold_only_the_notes_words_and_no_markup():
    src = concept.source(NOTES)
    labels = [ln.split('["', 1)[1].rsplit('"]', 1)[0] for ln in src.splitlines() if '["' in ln and ":::" in ln]
    assert labels and all(not any(ch in x for ch in '<>"[]{}|`\\') for x in labels)
    assert "Update it → revenue is 150" in src and "revenue * 1.25" not in src and "for example x = 1" in src
    assert "Key terms" not in src and "Assignment" not in src  # a short flow of the idea, not an inventory of the notes


def test_too_little_to_draw_gives_nothing():
    assert concept.source({"title": "Only a title"}) == ""
    assert concept.source({"title": "T", "what": "Same idea.", "recap": ["Same idea."]}) == ""


def test_a_concept_map_is_a_draft_picture_that_is_not_mistaken_for_the_illustration(db, monkeypatch, tmp_path):
    from app import assets, illustrate, media
    from app.models import CourseVersion
    from tests import factory as f
    drawn = []
    monkeypatch.setattr(illustrate, "OUT", tmp_path)
    monkeypatch.setattr(concept, "available", lambda: True)
    monkeypatch.setattr(concept, "draw", lambda src, out: drawn.append(out) or out.write_bytes(b"png"))
    t = f.tenant(db)
    o = f.offering(db, t)
    v = db.get(CourseVersion, o.current_version_id)
    v.status = "draft"
    notes = NOTES | {"title": "Variables"}
    lesson, _ = assets.save(db, v, "lesson:T1:en", node_id="T1", kind="lesson", content=notes, origin="ai", status="approved", user_id=None)
    first = concept.make(db, v, "T1", lesson, None)
    assert first and concept.make(db, v, "T1", lesson, None) is None  # once per topic
    (m,) = concept.maps(db, v, "T1")
    assert m.kind == "image" and m.status == "draft" and m.origin == "program" and m.content["state"] == "ready" and (tmp_path / f"{m.id}.png").exists()
    assert media._ready(db, v, "T1", "image") == []  # it is not the illustration: the video and the picture step ignore it
    assert media.makeable(lesson) is None

