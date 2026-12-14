"""In-app directory instead of an ERP: staff upload students, faculty, classes and enrolments as CSV or Excel; the
sheets go through the institution-feed preview and apply (conflicts, audit, idempotent); classes, withdrawals,
profiles; temporary passwords that must be changed before anything else; role limits."""
import io
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import sheets
from app.main import app
from app.models import AuditLog, Enrollment, Offering, Term, User
from tests import factory as f
from tests.conftest import as_user

API = "/api/v1"
STUDENTS = ("Roll No,Student Name,Email ID,Branch,Year,Sec\n"
            "21BB0001,Asha Rao,asha@d.example.org,BBA,2,A\n"
            "21BB0002,Ravi Kumar,ravi@d.example.org,BBA,2,A\n"
            "21BB0003,,noname@d.example.org,BBA,2,A\n")
CLASSES = "Course Code,Term,Section,Faculty ID\nDIR101,2026,A,EMP9\nNOPE999,2026,A,\n"
DEPTS = "Code,Department Name\nMGMT,Management\nCOM,Commerce\n"
PROGS = "Code,Programme Name,Dept\nBBA,Bachelor of Business Administration,Management\nBCOM,Bachelor of Commerce,COM\n"
ENROL = "Roll No,Course Code,Term,Section\n21BB0001,DIR101,2026,A\n21BB0002,DIR101,2026,A\n21BB0009,DIR101,2026,A\n"


def xlsx(rows: list[list[str]]) -> bytes:
    """A minimal Excel workbook (shared strings and a number cell), as Excel writes them."""
    strings = sorted({c for r in rows for c in r if not c.isdigit()})
    cells = "".join(
        f'<row r="{i}">' + "".join(
            f'<c r="{chr(65 + j)}{i}"><v>{c}.0</v></c>' if c.isdigit() else f'<c r="{chr(65 + j)}{i}" t="s"><v>{strings.index(c)}</v></c>'
            for j, c in enumerate(r)) + "</row>" for i, r in enumerate(rows, 1))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{cells}</sheetData></worksheet>")
    return buf.getvalue()


def world(db):
    t = f.tenant(db)
    for email, role in (("adm@d.example.org", "admin"), ("co@d.example.org", "coordinator"), ("fac@d.example.org", "faculty")):
        f.user(db, t, email, role)
    f.user(db, t, "learner@d.example.org")
    o = f.offering(db, t, "DIR101")  # the course DIR101 exists, with a published version
    db.commit()
    return t, o


def load(c, kind, data, name="sheet.csv", source="spreadsheet", apply=True):
    r = c.post(f"{API}/admin/directory/sheet", data={"kind": kind}, files={"file": (name, data, "text/csv")})
    assert r.status_code == 200, r.text
    sheet = r.json()
    pv = c.post(f"{API}/integrations/erp/preview", json={"feed": sheet["feed"], "source": source}).json()
    if apply:
        s = c.post(f"{API}/integrations/erp/sync", json={"feed": sheet["feed"], "source": source, "feed_hash": pv["feed_hash"]})
        assert s.status_code == 200, s.text
        return sheet, pv, s.json()
    return sheet, pv, None


def test_sheet_reader_headers_errors_and_excel():
    feed, errors, rows = sheets.to_feed("students", sheets.read(STUDENTS.encode(), "s.csv"))
    assert rows == 3 and [p.id for p in feed.people] == ["21BB0001", "21BB0002"] and errors == [{"row": 4, "error": "empty name"}]
    assert feed.people[0].profile() == {"institution_id": "21BB0001", "programme": "BBA", "year": "2", "section": "A"}
    feed, errors, _ = sheets.to_feed("programmes", sheets.read(PROGS.encode(), "p.csv"))
    assert not errors and [(u.kind, u.code, u.department) for u in feed.units] == [("programme", "BBA", "Management"), ("programme", "BCOM", "COM")]
    book = xlsx([["Employee ID", "Name", "Email", "Dept"], ["1001", "Meera Iyer", "meera@d.example.org", "Management"]])
    feed, errors, _ = sheets.to_feed("faculty", sheets.read(book, "f.xlsx"))
    assert not errors and (feed.people[0].id, feed.people[0].kind, feed.people[0].department) == ("1001", "faculty", "Management")
    feed, _, _ = sheets.to_feed("classes", sheets.read(CLASSES.encode(), "c.csv"))
    assert feed.offerings[0].id == "DIR101-2026-A" and feed.teaching[0].person == "EMP9"
    for bad, msg in ((b"Name,Email\nA,a@x.org\n", "Missing column"), (b"\xff\xfe", "UTF-8"), (b"", "empty")):
        try:
            sheets.to_feed("students", sheets.read(bad, "x.csv"))
            raise AssertionError("expected a sheet error")
        except sheets.SheetError as e:
            assert msg in str(e)
    assert sheets.template("enrolments").startswith("roll_no,course_code,term,section")


def test_spreadsheets_build_people_classes_and_enrolments(db):
    t, base = world(db)
    adm, co = as_user("adm@d.example.org"), as_user("co@d.example.org")

    load(adm, "departments", DEPTS.encode())
    load(adm, "programmes", PROGS.encode())
    _, pv, _ = load(adm, "faculty", b"Employee ID,Name,Email,Department\nEMP9,Meera Iyer,meera@d.example.org,Management\n")
    assert pv["counts"]["create"] == 1
    sheet, pv, run = load(adm, "students", STUDENTS.encode())
    assert sheet["error_count"] == 1 and pv["counts"]["create"] == 2 and run["source"] == "spreadsheet"
    asha = db.scalar(select(User).where(User.email == "asha@d.example.org"))
    assert asha.profile == {"institution_id": "21BB0001", "programme": "BBA", "department": "MGMT", "year": "2", "section": "A"}
    assert asha.password_hash is None
    assert db.scalar(select(User).where(User.email == "meera@d.example.org")).profile["department"] == "MGMT"  # named, stored as code

    _, pv, _ = load(adm, "classes", CLASSES.encode())
    assert {(c["kind"], c["action"]) for c in pv["changes"]} >= {("term", "create"), ("class", "create"), ("teaching", "create")}
    assert [c["ref"] for c in pv["conflicts"]] == ["NOPE999-2026-A"]  # unknown course: create it first
    off = db.scalar(select(Offering).where(Offering.external_id == "DIR101-2026-A"))
    assert off.current_version_id == base.current_version_id  # new classes start on the published release
    assert db.scalar(select(Term).where(Term.tenant_id == t.id, Term.external_id == "2026"))

    _, pv, _ = load(adm, "enrolments", ENROL.encode())
    assert pv["counts"]["create"] == 2 and any("21BB0009" in c["ref"] for c in pv["conflicts"])
    cls = next(c for c in adm.get(f"{API}/admin/classes").json() if c["external_id"] == "DIR101-2026-A")
    assert cls["learners"] == 2 and [x["name"] for x in cls["faculty"]] == ["Meera Iyer"] and cls["term"] == "2026"
    roster = adm.get(f"{API}/offerings/{off.id}/roster").json()
    assert {r["institution_id"] for r in roster} == {"21BB0001", "21BB0002"}

    # the same sheet again changes nothing; a corrected sheet updates in place
    _, pv, run = load(adm, "students", STUDENTS.encode())
    assert pv["counts"]["create"] == pv["counts"]["update"] == 0 and pv["counts"]["unchanged"] == 2
    # a learner withdrawn by hand comes back when the same enrolment sheet is uploaded again
    assert adm.post(f"{API}/admin/enrollments/withdraw", json={"user_id": str(asha.id), "offering_id": str(off.id)}).status_code == 200
    _, pv, run = load(adm, "enrolments", ENROL.encode())
    assert not run["replayed"] and [c["detail"] for c in pv["changes"] if c["action"] == "update"] == [cls["title"] + " (reactivate)"]
    _, pv, _ = load(adm, "students", STUDENTS.replace("BBA,2,A\n21BB0002", "BBA,2,B\n21BB0002").encode())
    assert {c["detail"] for c in pv["changes"] if c["action"] == "update"} == {"section"}
    db.expire_all()
    assert db.get(User, asha.id).profile["section"] == "B" and db.scalar(select(User).where(User.email == "asha@d.example.org")).id == asha.id

    # coordinators preview but cannot apply; faculty and learners cannot read sheets
    sheet, pv, _ = load(co, "students", STUDENTS.encode(), apply=False)
    assert co.post(f"{API}/integrations/erp/sync", json={"feed": sheet["feed"], "source": "spreadsheet", "feed_hash": pv["feed_hash"]}).status_code == 403
    for who in ("fac@d.example.org", "learner@d.example.org"):
        c = as_user(who)
        assert c.post(f"{API}/admin/directory/sheet", data={"kind": "students"}, files={"file": ("s.csv", STUDENTS.encode())}).status_code == 403
        assert c.get(f"{API}/admin/classes").status_code == 403


def test_temporary_passwords_force_a_change_and_withdrawal_ends_access(db):
    t, o = world(db)
    learner = f.user(db, t, "new@d.example.org")
    learner.password_hash = None
    f.enroll(db, learner, o)
    db.commit()
    adm = as_user("adm@d.example.org")
    assert as_user("co@d.example.org").post(f"{API}/admin/people/passwords", json={"offering_id": str(o.id)}).status_code == 403
    r = adm.post(f"{API}/admin/people/passwords", json={"offering_id": str(o.id)}).json()
    assert r["count"] == 1 and r["people"][0]["email"] == "new@d.example.org"
    temp = r["people"][0]["password"]
    assert adm.post(f"{API}/admin/people/passwords", json={"offering_id": str(o.id)}).json()["count"] == 0  # already has one

    c = TestClient(app)
    me = c.post(f"{API}/auth/login", json={"email": "new@d.example.org", "password": temp}).json()
    assert me["must_change_password"] is True
    h = {"x-csrf-token": me["csrf_token"]}
    assert c.get(f"{API}/me/enrollments").json()["error"]["code"] == "password_change_required"
    assert c.post(f"{API}/me/password", json={"current_password": "wrong-password", "new_password": "a-new-pass-123"}, headers=h).status_code == 403
    assert c.post(f"{API}/me/password", json={"current_password": temp, "new_password": temp}, headers=h).status_code == 422
    ok = c.post(f"{API}/me/password", json={"current_password": temp, "new_password": "a-new-pass-123"}, headers=h)
    assert ok.status_code == 200 and ok.json()["must_change_password"] is False
    assert [e["offering_id"] for e in c.get(f"{API}/me/enrollments").json()] == [str(o.id)]

    w = adm.post(f"{API}/admin/enrollments/withdraw", json={"user_id": str(learner.id), "offering_id": str(o.id)})
    assert w.json()["status"] == "withdrawn" and c.get(f"{API}/me/enrollments").json() == []
    assert c.get(f"{API}/offerings/{o.id}/my-map").status_code == 404
    assert adm.post(f"{API}/admin/enrollments", json={"user_id": str(learner.id), "offering_id": str(o.id)}).status_code == 201
    db.expire_all()
    assert db.scalar(select(Enrollment).where(Enrollment.user_id == learner.id)).status == "active"
    actions = set(db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == t.id)))
    assert {"people.temporary_passwords", "auth.password_change", "enrollment.withdraw", "enrollment.reactivate"} <= actions
    assert temp not in str(list(db.scalars(select(AuditLog.detail).where(AuditLog.tenant_id == t.id))))  # never logged


def test_profile_edit_and_role_removal(db):
    t, o = world(db)
    u = f.user(db, t, "p@d.example.org")
    db.commit()
    adm = as_user("adm@d.example.org")
    load(adm, "departments", DEPTS.encode())
    load(adm, "programmes", PROGS.encode())
    assert adm.put(f"{API}/admin/people/{u.id}", json={"profile": {"programme": "BTECH"}}).json()["error"]["code"] == "unknown_unit"
    r = adm.put(f"{API}/admin/people/{u.id}", json={"profile": {"institution_id": "21BB0100", "programme": "bachelor of commerce", "section": "C"}})
    assert r.status_code == 200 and r.json()["profile"] == {"institution_id": "21BB0100", "programme": "BCOM", "department": "COM", "section": "C"}
    assert [x["display_name"] for x in adm.get(f"{API}/admin/people", params={"programme": "BCOM"}).json()] == [u.display_name]
    assert any(p["profile"].get("institution_id") == "21BB0100" for p in adm.get(f"{API}/admin/people", params={"q": "21BB0100"}).json())
    assert adm.post(f"{API}/admin/people/{u.id}/roles", json={"role": "faculty", "offering_id": str(o.id)}).status_code == 201
    assert adm.post(f"{API}/admin/people/{u.id}/roles/remove", json={"role": "faculty", "offering_id": str(o.id)}).json() == {"removed": True}
    me = db.scalar(select(User).where(User.email == "adm@d.example.org"))
    assert adm.post(f"{API}/admin/people/{me.id}/roles/remove", json={"role": "admin"}).status_code == 409
    assert adm.put(f"{API}/admin/people/{me.id}", json={"active": False}).status_code == 409
    assert as_user("co@d.example.org").put(f"{API}/admin/people/{u.id}", json={"display_name": "X"}).status_code == 403


def test_departments_and_programmes(db):
    t, _ = world(db)
    db.commit()
    adm, co = as_user("adm@d.example.org"), as_user("co@d.example.org")
    _, pv, _ = load(adm, "departments", DEPTS.encode())
    assert pv["counts"]["create"] == 2
    bad = ("Code,Name,Department\nBBA,BBA,Management\nBBA,Again,MGMT\nBSC,Bachelor of Science,Science\n"
           "X1,Bachelor of Commerce,COM\nBCOM,Bachelor of Commerce,COM\n")
    _, pv, _ = load(adm, "programmes", bad.encode())
    assert {c["ref"]: c["reason"] for c in pv["conflicts"]}.keys() == {"BBA", "BSC", "BCOM"}  # duplicate, unknown dept, name taken
    assert [c["ref"] for c in pv["changes"] if c["action"] == "create"] == ["BBA", "X1"]

    # people must name a programme/department on the lists; names resolve to codes; mismatches are conflicts
    rows = ("Roll No,Name,Email,Programme,Year,Section\n"
            "R1,One,r1@d.example.org,bba,1,A\nR2,Two,r2@d.example.org,BTECH,1,A\n")
    _, pv, _ = load(adm, "students", rows.encode())
    assert [c["ref"] for c in pv["conflicts"]] == ["R2"] and "not in the list" in pv["conflicts"][0]["reason"]
    one = db.scalar(select(User).where(User.email == "r1@d.example.org"))
    assert (one.profile["programme"], one.profile["department"]) == ("BBA", "MGMT")
    feed = {"people": [{"id": "E1", "name": "F", "email": "f1@d.example.org", "programme": "BBA", "department": "COM"}]}
    pv = adm.post(f"{API}/integrations/erp/preview", json={"feed": feed, "source": "spreadsheet"}).json()
    assert "belongs to department MGMT" in pv["conflicts"][0]["reason"]

    lists = adm.get(f"{API}/admin/units").json()
    mg = next(x for x in lists["departments"] if x["code"] == "MGMT")
    bba = next(x for x in lists["programmes"] if x["code"] == "BBA")
    com = next(x for x in lists["departments"] if x["code"] == "COM")
    assert (mg["people"], mg["programmes"], bba["people"], bba["department"]) == (1, 1, 1, "MGMT")
    assert co.put(f"{API}/admin/units/{bba['id']}", json={"name": "X"}).status_code == 403
    assert adm.put(f"{API}/admin/units/{bba['id']}", json={"name": "BBA (Honours)"}).json()["code"] == "BBA"
    assert adm.put(f"{API}/admin/units/{bba['id']}", json={"department_id": com["id"]}).status_code == 200
    db.expire_all()
    assert db.get(User, one.id).profile["department"] == "COM"  # moving a programme moves its people's department
    assert adm.put(f"{API}/admin/units/{mg['id']}", json={"department_id": com["id"]}).status_code == 422
    assert adm.delete(f"{API}/admin/units/{bba['id']}").json()["error"]["code"] == "unit_in_use"
    x1 = next(x for x in adm.get(f"{API}/admin/units").json()["programmes"] if x["code"] == "X1")
    assert co.delete(f"{API}/admin/units/{x1['id']}").status_code == 403
    assert adm.delete(f"{API}/admin/units/{x1['id']}").status_code == 204
    assert adm.delete(f"{API}/admin/units/{mg['id']}").status_code == 204  # nothing left in it
    assert set(db.scalars(select(AuditLog.action).where(AuditLog.tenant_id == t.id))) >= {"org.unit_edit", "org.unit_delete"}
