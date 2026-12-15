"""Faculty videos: links attached per topic, reviewed like other material, shown to learners only when approved."""
import pytest

from app import videos
from app.models import Asset, Tenant
from tests import factory as f
from tests.conftest import as_user
from tests.test_08_09_generation import setup
from tests.test_12_alternatives import world

API = "/api/v1"
YT = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_parse_links():
    assert videos.parse("https://youtu.be/dQw4w9WgXcQ?t=90")["embed"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?start=90"
    assert videos.parse(YT, 10, 70)["embed"].endswith("?start=10&end=70")
    assert videos.parse("https://drive.google.com/file/d/1AbCdEfGhIjK/view")["embed"] == "https://drive.google.com/file/d/1AbCdEfGhIjK/preview"
    assert videos.parse("https://lms.example.edu/rec/42") == {"provider": "link", "embed": None, "start": None, "end": None}
    for bad, start, end in (("http://youtu.be/dQw4w9WgXcQ", None, None), ("javascript:alert(1)", None, None),
                            ("https://youtube.com/watch?v=short", None, None), (YT, 60, 30)):
        with pytest.raises(ValueError):
            videos.parse(bad, start, end)


def test_faculty_attach_video_to_draft_topic(db):
    _, _, vid, _ = setup(db)
    fac = as_user("fac@a.example.org")
    url = f"{API}/versions/{vid}/topics/W3.1/videos"
    r = fac.post(url, json={"title": "Joins explained", "url": YT, "start": 30, "end": 300, "note": "Watch the left join part"})
    assert r.status_code == 201 and r.json()["status"] == "draft" and r.json()["provider"] == "youtube", r.json()
    assert fac.post(url, json={"title": "Again", "url": YT}).json()["error"]["code"] == "duplicate_video"
    assert fac.post(url, json={"title": "Plain http", "url": "http://x.example.org/v"}).json()["error"]["code"] == "invalid_video"
    assert fac.post(f"{API}/versions/{vid}/topics/NOPE/videos", json={"title": "x video", "url": YT}).status_code == 404
    assert as_user("s@a.example.org").post(url, json={"title": "mine", "url": YT}).status_code == 403
    d = fac.get(f"{API}/versions/{vid}/topics/W3.1").json()
    assert d["version_status"] == "draft" and [v["title"] for v in d["videos"]] == ["Joins explained"]


def test_learner_sees_only_approved_videos_and_published_is_frozen(db):
    o, v = world(db)
    staff = _staff(db, v)
    url = f"{API}/versions/{v.id}/topics/W3.1/videos"
    assert staff.post(url, json={"title": "Joins explained", "url": YT}).json()["error"]["code"] == "version_frozen"
    v.status = "draft"
    db.commit()
    a_id = staff.post(url, json={"title": "Joins explained", "url": YT}).json()["id"]
    staff.post(url, json={"title": "Not accepted yet", "url": "https://lms.example.edu/rec/1"})
    db.get(Asset, a_id).status = "approved"
    v.status = "published"
    db.commit()
    r = as_user("stu@a.example.org").get(f"{API}/nodes/W3.1/assets", params={"offering_id": str(o.id)}).json()
    assert [x["title"] for x in r["videos"]] == ["Joins explained"] and r["videos"][0]["embed"].startswith("https://www.youtube-nocookie.com/")


def _staff(db, v):
    t = db.get(Tenant, v.tenant_id)
    f.user(db, t, "fac@a.example.org", "faculty")
    db.commit()
    return as_user("fac@a.example.org")
