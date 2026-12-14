import io
import zipfile

from tests import factory as f
from tests.conftest import as_user
from tests.pdfs import make_pdf

HANDOUT = "26BB1314E Business Analytics Essentials\nModule 1 Business questions\nWeek 1 CEO decisions\nCO1 Frame questions"


def setup(db):
    t = f.tenant(db)
    f.user(db, t, "admin@a.example.org", "admin")
    f.user(db, t, "fac@a.example.org", "faculty")
    f.user(db, t, "s@a.example.org", "learner")
    db.commit()
    c = as_user("admin@a.example.org")
    r = c.post("/api/v1/courses", json={"code": "26BB1314E", "title": "Business Analytics Essentials", "credits": 3,
                                        "ltps": "2-0-2-0", "weeks": 12, "discipline": "management",
                                        "outcomes": [{"code": "CO1", "text": "Frame questions", "target_btl": 3}]})
    assert r.status_code == 201, r.text
    return c, r.json()


def upload(c, course_id, data, name="handout.pdf", kind="handout", rights="owned"):
    return c.post(f"/api/v1/courses/{course_id}/sources", data={"kind": kind, "rights": rights},
                  files={"file": (name, data, "application/pdf")})


def test_wizard_creates_course_with_draft_version(db):
    c, course = setup(db)
    assert course["versions"][0]["status"] == "draft"
    assert c.post("/api/v1/courses", json={"code": "26bb1314e", "title": "Dup"}).json()["error"]["code"] == "course_code_exists"
    assert c.post("/api/v1/courses", json={"code": "X1", "title": "Bad", "ltps": "a-b"}).status_code == 422


def test_handout_extracts_pages_and_tables(db):
    c, course = setup(db)
    r = upload(c, course["id"], make_pdf([HANDOUT, "Item  Marks\nQuiz  10\nExam  40"]))
    assert r.status_code == 201
    doc = r.json()
    assert doc["job"]["status"] == "succeeded"
    full = c.get(f"/api/v1/sources/{doc['id']}").json()
    assert full["status"] == "extracted" and len(full["pages"]) == 2
    assert "CEO decisions" in full["pages"][0]["text"]
    assert full["pages"][1]["tables"][0][0] == ["Item", "Marks"]
    assert c.get(f"/api/v1/jobs/{doc['job']['id']}").json()["result"]["pages"] == 2


def test_reupload_same_file_reuses_extraction(db):
    c, course = setup(db)
    pdf = make_pdf([HANDOUT])
    first = upload(c, course["id"], pdf).json()
    second = upload(c, course["id"], pdf).json()
    assert "job" not in second and second["reused_from"] == first["id"]
    assert second["version_no"] == 2
    assert c.get(f"/api/v1/sources/{second['id']}").json()["pages"][0]["text"].startswith("26BB1314E")


def test_blank_page_is_flagged_not_published(db):
    c, course = setup(db)
    doc = upload(c, course["id"], make_pdf([HANDOUT, ""])).json()
    full = c.get(f"/api/v1/sources/{doc['id']}").json()
    assert full["status"] == "needs_review"
    assert "blank_page" in full["pages"][1]["flags"]


def test_password_protected_pdf_is_surfaced_and_cannot_be_accepted(db):
    c, course = setup(db)
    doc = upload(c, course["id"], make_pdf([HANDOUT], password="secret")).json()
    full = c.get(f"/api/v1/sources/{doc['id']}").json()
    assert full["status"] == "needs_review" and "password_protected" in full["flags"]
    assert c.post(f"/api/v1/sources/{doc['id']}/resolve", json={"note": "looks fine"}).json()["error"]["code"] == "cannot_accept"


def test_conflicting_course_code_is_surfaced(db):
    c, course = setup(db)
    doc = upload(c, course["id"], make_pdf(["22CS9999 Operating Systems handout"])).json()
    full = c.get(f"/api/v1/sources/{doc['id']}").json()
    assert full["status"] == "needs_review"
    assert any(fl.startswith("course_code_conflict:22CS9999") for fl in full["flags"])
    r = c.post(f"/api/v1/sources/{doc['id']}/resolve", json={"note": "Checked: cross-listed handout"})
    assert r.json()["status"] == "extracted"


def test_unsafe_and_unsupported_files_quarantined(db):
    c, course = setup(db)
    assert upload(c, course["id"], b"MZ\x90\x00binary", name="x.exe").json()["status"] == "quarantined"
    assert upload(c, course["id"], b"\x89PNG....", name="x.png").json()["status"] == "quarantined"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/presentation.xml", "<p/>")
        z.writestr("ppt/vbaProject.bin", "macro")
    assert upload(c, course["id"], buf.getvalue(), name="x.pptm").json()["status"] == "quarantined"


def test_pptx_text_extraction_and_page_correction(db):
    c, course = setup(db)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/presentation.xml", "<p/>")
        z.writestr("ppt/slides/slide2.xml", "<p:sld><a:t>Window functions</a:t></p:sld>")
        z.writestr("ppt/slides/slide1.xml", "<p:sld><a:t>SQL joins &amp; keys</a:t></p:sld>")
    doc = upload(c, course["id"], buf.getvalue(), name="deck.pptx", kind="pptx").json()
    full = c.get(f"/api/v1/sources/{doc['id']}").json()
    assert [pg["text"] for pg in full["pages"]] == ["SQL joins & keys", "Window functions"]
    r = c.put(f"/api/v1/sources/{doc['id']}/pages/1", json={"corrected_text": "SQL joins and keys"})
    assert r.status_code == 200


def test_role_boundaries(db):
    c, course = setup(db)
    fac, s = as_user("fac@a.example.org"), as_user("s@a.example.org")
    assert upload(fac, course["id"], make_pdf([HANDOUT])).status_code == 403
    assert s.get(f"/api/v1/courses/{course['id']}").status_code == 403
    assert fac.get(f"/api/v1/courses/{course['id']}").status_code == 200
    t2 = f.tenant(db, "uni-b")
    f.user(db, t2, "admin@b.example.org", "admin")
    db.commit()
    other = as_user("admin@b.example.org")
    assert other.get(f"/api/v1/courses/{course['id']}").status_code == 404
    assert upload(other, course["id"], make_pdf([HANDOUT])).status_code == 404
