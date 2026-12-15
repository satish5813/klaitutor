"""One-upload course start: course details and COs read from the handout, then the same file attached as the handout."""
from sqlalchemy import select

from app import handout
from app.models import Outcome
from tests import factory as f
from tests.conftest import as_user
from tests.pdfs import make_pdf

API = "/api/v1"
PAGE1 = ("K L Deemed to be University\nDepartment of Mechanical Engineering - KLVZA\nCourse Handout\n"
         "Course Title : ROBOTICS AND MECHATRONICS\nCourse Code : 24ME3122F\nL-T-P-S Structure : 2-0-2-0\nCredits : 3\n"
         "Pre-requisite : KDOM\nCourse Coordinator : Sample Person")
PAGE2 = ("COURSE OUTCOMES (COs):\nCO No Course Outcome (CO) Blooms Taxonomy Level (BTL) Mapped PO & PSOs\n"
         "CO1 Understand the fundamentals of Robotics and Mechatronics 2 PO1, PO2, PS0 1\n"
         "CO2\nApply different types of sensors and\nactuators used in robotic systems.\n3 PO1, PO2,\nPS0 1\n"
         "CO3 Analyze kinematics using computational software tools 4 PO5, PSO 1\n\nCOURSE OUTCOME INDICATORS (COIs):\nCO 1 2 noise")


def test_reader_finds_header_and_co_table():
    got = handout.read([{"page_no": 1, "text": PAGE1}, {"page_no": 2, "text": PAGE2}])
    assert (got["code"], got["title"], got["ltps"], got["credits"], got["prerequisite"], got["department"]) == \
        ("24ME3122F", "Robotics and Mechatronics", "2-0-2-0", 3.0, "KDOM", "Mechanical Engineering")
    assert [(o["code"], o["btl"], o["pos"]) for o in got["outcomes"]] == [
        ("CO1", 2, ["PO1", "PO2", "PSO1"]), ("CO2", 3, ["PO1", "PO2", "PSO1"]), ("CO3", 4, ["PO5", "PSO1"])]
    assert got["outcomes"][1]["text"] == "Apply different types of sensors and actuators used in robotic systems"
    assert got["found"]["code"]["page"] == 1 and got["found"]["outcomes"]["page"] == 2
    other = handout.read([{"page_no": 1, "text": "ROBOTICS AND CONTROL : THEORY AND PRACTICE\nCourse Code: 23ME02HF L-T-P-S: 3-0-2-0\nCredits: 4"}])
    assert other["title"] == "Robotics and Control: Theory and Practice" and other["code"] == "23ME02HF" and other["ltps"] == "3-0-2-0"


def test_upload_once_preview_then_create_attaches_handout(db, tmp_path):
    t = f.tenant(db)
    f.user(db, t, "adm@h.example.org", "admin")
    f.user(db, t, "fac@h.example.org", "faculty")
    db.commit()
    c = as_user("adm@h.example.org")
    pdf = make_pdf([PAGE1, PAGE2])
    assert as_user("fac@h.example.org").post(f"{API}/courses/handout-preview", files={"file": ("h.pdf", pdf, "application/pdf")}).status_code == 403
    pre = c.post(f"{API}/courses/handout-preview", files={"file": ("h.pdf", pdf, "application/pdf")}).json()
    assert pre["code"] == "24ME3122F" and len(pre["outcomes"]) == 3 and pre["ai_used"] is False and "existing_course_id" not in pre
    assert c.get(f"{API}/courses").json() == []  # nothing saved by the preview
    course = c.post(f"{API}/courses", json={"code": pre["code"], "title": pre["title"], "ltps": pre["ltps"], "credits": pre["credits"],
                                            "prerequisite": pre["prerequisite"], "from_handout": True,
                                            "outcomes": [{"code": o["code"], "text": o["text"], "target_btl": o["btl"], "pos": o["pos"]}
                                                         for o in pre["outcomes"]]}).json()
    assert course["settings"]["prerequisite"] == "KDOM"
    co1 = db.scalar(select(Outcome).where(Outcome.code == "CO1"))
    assert co1.target_btl == 2 and co1.source == "read from the handout; handout maps it to PO1, PO2, PSO1"
    src = c.post(f"{API}/courses/{course['id']}/sources", data={"kind": "handout", "rights": "owned"},
                 files={"file": ("h.pdf", pdf, "application/pdf")}).json()
    assert src["status"] == "extracted"  # code in the file matches the course: no conflict flag
    again = c.post(f"{API}/courses/handout-preview", files={"file": ("h.pdf", pdf, "application/pdf")}).json()
    assert again["existing_course_id"] == course["id"]
    bad = c.post(f"{API}/courses/handout-preview", files={"file": ("x.exe", b"MZ\x90\x00binary", "application/octet-stream")})
    assert bad.status_code == 422


def test_scanned_handout_says_why_and_ocr_fills_pages(db, monkeypatch):
    from app import extraction
    t = f.tenant(db)
    f.user(db, t, "adm@h.example.org", "admin")
    db.commit()
    c = as_user("adm@h.example.org")
    scanned = [{"page_no": 1, "text": "", "method": "none", "flags": ["low_text_scan", "ocr_unavailable"], "tables": []}]
    monkeypatch.setattr(extraction, "extract", lambda data, kind, ocr_limit=None: ([dict(p) for p in scanned], []))
    monkeypatch.setattr(extraction, "ocr_available", lambda: False)
    r = c.post(f"{API}/courses/handout-preview", files={"file": ("scan.pdf", make_pdf(["x"]), "application/pdf")}).json()
    assert r["error"]["code"] == "scanned_pdf" and "OCR) is not installed" in r["error"]["message"] and "scan.pdf" in r["error"]["message"]

    monkeypatch.undo()
    monkeypatch.setattr(extraction, "ocr_available", lambda: True)
    monkeypatch.setattr(extraction, "ocr_page", lambda data, no, lang="eng": PAGE1 if no == 1 else "")
    pages = [dict(p) for p in scanned] + [{"page_no": 2, "text": "", "method": "none", "flags": ["low_text_scan"], "tables": []}]
    extraction._ocr(b"%PDF", pages, limit=None)
    assert pages[0]["method"] == "ocr" and pages[0]["flags"] == ["ocr_check_text"] and "24ME3122F" in pages[0]["text"]
    assert pages[1]["method"] == "none"  # nothing recognised: stays flagged as a scan
    assert handout.read(pages)["code"] == "24ME3122F"


def test_blank_pdf_is_named_as_empty(db):
    t = f.tenant(db)
    f.user(db, t, "adm@h.example.org", "admin")
    db.commit()
    r = as_user("adm@h.example.org").post(f"{API}/courses/handout-preview", files={"file": ("page.pdf", make_pdf([""]), "application/pdf")}).json()
    assert r["error"]["code"] == "blank_pdf" and "is empty" in r["error"]["message"] and "Page Source" in r["error"]["message"]


def test_course_web_page_chips_and_heading():
    from app import extraction
    html = ('<nav>E99 Pricing Studio Basics 26EX9002 · Self-Learning Material</nav><div class="chips"><span class="chip">LTPS 0-0-6-0</span>'
            '<span class="chip">2 credits</span><span class="chip">6 lab hours / week</span><span class="chip">Prerequisites: D1 Python</span>'
            '<span class="chip">Course lead: X</span></div>')
    r = handout.read(extraction.html_pages(html))
    assert (r["code"], r["title"], r["ltps"], r["credits"], r["prerequisite"]) == ("26EX9002", "Pricing Studio Basics", "0-0-6-0", 2.0, "D1 Python")
