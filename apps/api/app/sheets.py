"""Spreadsheets staff fill in place of an ERP: departments, programmes, students, faculty, classes and enrolments. CSV or Excel (.xlsx, read with
the standard library). Each sheet becomes an institution feed (app.erp.Feed), so it goes through the same preview,
conflict report and idempotent apply as an ERP export. Sheets are untrusted data: only cell text is read."""
import csv
import io
import re
import zipfile
from xml.etree import ElementTree

from pydantic import ValidationError

from app.erp import ClassRow, Feed, Link, Person, Unit

MAX_ROWS, MAX_UNZIPPED = 20000, 50 * 1024 * 1024
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# kind -> {field: accepted header names}; first field of each kind is required
KINDS = {
    "departments": {"code": ("code", "department_code", "dept_code", "short_name"), "name": ("name", "department", "department_name", "dept_name")},
    "programmes": {"code": ("code", "programme_code", "program_code", "short_name"),
                   "name": ("name", "programme", "program", "programme_name", "program_name"),
                   "department": ("department", "dept", "department_code", "dept_code")},
    "students": {"roll_no": ("roll_no", "roll_number", "regd_no", "registration_no", "registration_number", "student_id", "id"),
                 "name": ("name", "student_name", "full_name"), "email": ("email", "email_id", "mail", "email_address"),
                 "programme": ("programme", "program", "branch", "degree"), "year": ("year", "study_year", "batch"),
                 "section": ("section", "sec")},
    "faculty": {"employee_id": ("employee_id", "emp_id", "faculty_id", "staff_id", "id"), "name": ("name", "faculty_name", "full_name"),
                "email": ("email", "email_id", "mail", "email_address"), "department": ("department", "dept")},
    "classes": {"course_code": ("course_code", "course", "subject_code", "code"), "term": ("term", "semester", "academic_year", "session"),
                "section": ("section", "sec"), "faculty_id": ("faculty_id", "faculty", "employee_id", "emp_id", "teacher_id"),
                "title": ("title", "class_title", "name")},
    "enrolments": {"roll_no": ("roll_no", "roll_number", "regd_no", "registration_no", "student_id", "id"),
                   "course_code": ("course_code", "course", "subject_code", "code"), "term": ("term", "semester", "academic_year", "session"),
                   "section": ("section", "sec")},
}
REQUIRED = {"departments": ("code", "name"), "programmes": ("code", "name", "department"),
            "students": ("roll_no", "name", "email"), "faculty": ("employee_id", "name", "email"),
            "classes": ("course_code", "term"), "enrolments": ("roll_no", "course_code", "term")}


class SheetError(Exception):
    pass


def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (h or "").strip().lower()).strip("_")


def class_id(course: str, term: str, section: str) -> str:
    """The class key used everywhere: COURSE-TERM-SECTION, e.g. 26BB1314E-2026-A."""
    return "-".join(re.sub(r"\s+", "", x).upper() for x in (course, term, section) if x and x.strip())[:64]


def _xlsx(data: bytes) -> list[list[str]]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise SheetError("This is not a readable Excel file") from e
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
        raise SheetError("The Excel file expands beyond the safe limit")
    names = z.namelist()
    shared = []
    if "xl/sharedStrings.xml" in names:
        for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    sheet = next((n for n in ("xl/worksheets/sheet1.xml",) if n in names), None) or next(
        (n for n in sorted(names) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")), None)
    if not sheet:
        raise SheetError("The Excel file has no worksheet")
    rows = []
    for r in ElementTree.fromstring(z.read(sheet)).iter(f"{{{NS['m']}}}row"):
        cells: dict[int, str] = {}
        for c in r.findall("m:c", NS):
            col = sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(re.sub(r"\d", "", c.get("r", "A")))))
            v, t = c.find("m:v", NS), c.get("t")
            if t == "s" and v is not None:
                val = shared[int(v.text)] if v.text and int(v.text) < len(shared) else ""
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
            else:
                val = v.text if v is not None and v.text else ""
                val = val[:-2] if re.fullmatch(r"\d+\.0", val) else val  # whole numbers stored as floats (roll numbers, years)
            cells[col] = val
        if cells:
            rows.append([cells.get(i, "") for i in range(1, max(cells) + 1)])
        if len(rows) > MAX_ROWS + 1:
            raise SheetError(f"At most {MAX_ROWS} rows per sheet")
    return rows


def read(data: bytes, filename: str) -> list[list[str]]:
    name = filename.lower()
    if data[:4] == b"PK\x03\x04" or name.endswith(".xlsx"):
        return _xlsx(data)
    if name.endswith((".xls",)):
        raise SheetError("Old .xls files are not supported; save the sheet as .xlsx or CSV")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise SheetError("CSV files must be saved as UTF-8") from e
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) > MAX_ROWS + 1:
        raise SheetError(f"At most {MAX_ROWS} rows per sheet")
    return rows


def to_feed(kind: str, rows: list[list[str]]) -> tuple[Feed, list[dict], int]:
    """Returns (feed, row errors, data rows). Header names are matched loosely (Roll No, roll_number, Regd No …)."""
    if kind not in KINDS:
        raise SheetError(f"Sheet type must be one of {', '.join(KINDS)}")
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if not rows:
        raise SheetError("The sheet is empty")
    head = [_norm(h) for h in rows[0]]
    cols = {f: next((head.index(a) for a in aliases if a in head), None) for f, aliases in KINDS[kind].items()}
    missing = [f for f in REQUIRED[kind] if cols[f] is None]
    if missing:
        raise SheetError(f"Missing column(s): {', '.join(missing)}. The first row must hold the column names.")
    units, people, offerings, enrol, teach, errors = [], [], [], [], [], []
    for n, r in enumerate(rows[1:], 2):
        val = {f: (r[i].strip() if i is not None and i < len(r) else "") for f, i in cols.items()}
        if gaps := [f for f in REQUIRED[kind] if not val[f]]:
            errors.append({"row": n, "error": f"empty {', '.join(gaps)}"})
            continue
        try:
            if kind in ("departments", "programmes"):
                units.append(Unit(kind=kind[:-1], code=val["code"], name=val["name"], department=val.get("department", "")))
            elif kind == "students":
                people.append(Person(id=val["roll_no"], name=val["name"], email=val["email"], kind="learner",
                                     programme=val["programme"], year=val["year"], section=val["section"]))
            elif kind == "faculty":
                people.append(Person(id=val["employee_id"], name=val["name"], email=val["email"], kind="faculty", department=val["department"]))
            elif kind == "classes":
                cid = class_id(val["course_code"], val["term"], val["section"])
                offerings.append(ClassRow(id=cid, course=val["course_code"], term=val["term"], section=val["section"], title=val["title"]))
                teach += [Link(person=x.strip(), offering=cid) for x in re.split(r"[;,/]", val["faculty_id"]) if x.strip()]
            else:
                enrol.append(Link(person=val["roll_no"], offering=class_id(val["course_code"], val["term"], val["section"])))
        except ValidationError as e:
            errors.append({"row": n, "error": "; ".join(f"{x['loc'][0]}: {x['msg']}" for x in e.errors())})
    return Feed(units=units, people=people, offerings=offerings, enrolments=enrol, teaching=teach), errors, len(rows) - 1


def template(kind: str) -> str:
    """Header row plus one example row (example values are labelled as such)."""
    ex = {"departments": ["MGMT", "Management"], "programmes": ["BBA", "Bachelor of Business Administration", "MGMT"],
          "students": ["21BB0001", "Example Student", "student@example.org", "BBA", "2", "A"],
          "faculty": ["EMP1001", "Example Faculty", "faculty@example.org", "Management"],
          "classes": ["26BB1314E", "2026", "A", "EMP1001", ""],
          "enrolments": ["21BB0001", "26BB1314E", "2026", "A"]}[kind]
    buf = io.StringIO()
    csv.writer(buf).writerows([list(KINDS[kind]), ex])
    return buf.getvalue()
