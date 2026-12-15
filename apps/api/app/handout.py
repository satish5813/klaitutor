"""Course details read from the handout itself, so a course starts from one PDF upload.

Rule-based first (the labelled header block and the CO table that KL handouts print); with AI on, the model fills
only the fields the rules missed. Everything is a proposal shown in the form for staff to check before saving."""
import re

from sqlalchemy.orm import Session

from app import gateway
from app.curriculum import _title, parse_outline
from app.extraction import CODE_RE

LABEL = r"\s*[:\-–]\s*"
FIELDS = {
    "title": re.compile(rf"Course\s*(?:Title|Name){LABEL}([^\n]+)", re.I),
    "code": re.compile(r"Course\s*Code\s*[:\-–]?\s*([A-Z0-9][A-Z0-9\-_.]{3,39})", re.I),
    "ltps": re.compile(r"\bL\s*-?\s*T\s*-?\s*P(?:\s*-?\s*S)?(?:\s*Structure)?\s*[:\-–]?\s*(\d{1,2}(?:\s*-\s*\d{1,2}){2,3})", re.I),
    "credits": re.compile(r"Credits?[ \t]*[:\-–‘’'.;]?[ \t]*(\d{1,2}(?:\.\d)?)\b", re.I),  # same line; OCR often misreads the colon
    "prerequisite": re.compile(rf"Pre-?\s*requisites?{LABEL}([^\n]+)", re.I),
    "department": re.compile(r"Department\s+of\s+([A-Za-z&,. ]+?)\s*(?:[-–]|\n|$)", re.I),
}
CO_BLOCK = re.compile(r"COURSE\s+OUTCOMES?\b(.*?)(?=\n\s*COURSE\s+OUTCOME\s+INDICATORS|\n\s*[A-Z][A-Z &()/-]{12,}:\s*\n|$)", re.S | re.I)
CO_ROW = re.compile(r"(?:^|\s)CO\s?(\d{1,2})\s+(.+?)\s+([1-6])\s+((?:P[OS][O0]?\s*\d+\s*,?\s*)+)(?=\s+CO\s?\d|$)", re.S)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" .;:-–")


def outcomes(text: str) -> list[dict]:
    """COs from the outcomes table: number, statement, BTL digit and the mapped PO/PSO codes."""
    m = CO_BLOCK.search(text)
    if not m:
        return []
    out, seen = [], set()
    for r in CO_ROW.finditer(re.sub(r"\s+", " ", m.group(1))):
        code = f"CO{int(r.group(1))}"
        if code in seen:
            continue
        seen.add(code)
        pos = [re.sub(r"\s+", "", p).upper().replace("PS0", "PSO") for p in re.findall(r"P[OS][O0]?\s*\d+", r.group(4))]
        out.append({"code": code, "text": _clean(r.group(2))[:500], "btl": int(r.group(3)), "pos": pos})
    return out


def read(pages: list[dict]) -> dict:
    """Course details found in the first pages, each with the page and the line it came from."""
    head = "\n".join(p["text"] for p in pages[:6])
    out: dict = {"found": {}}
    for field, rx in FIELDS.items():
        for p in pages[:6]:
            if m := rx.search(p["text"]):
                val = _clean(m.group(1))
                if field == "code":
                    val = val.upper()
                    if not re.search(r"\d", val):
                        continue
                if field == "ltps":
                    val = re.sub(r"\s+", "", val)
                out[field] = _title(val) if field in ("title", "department") else val
                out["found"][field] = {"page": p["page_no"], "excerpt": _clean(m.group(0))[:160], "scan": p.get("method") == "ocr"}
                break
    if "credits" not in out:  # "2 credits"
        for p in pages[:6]:
            if m := re.search(r"\b(\d{1,2}(?:\.\d)?)[ \t]*credits?\b", p["text"], re.I):
                out["credits"], out["found"]["credits"] = m.group(1), {"page": p["page_no"], "excerpt": m.group(0)}
                break
    if "code" not in out and (codes := CODE_RE.findall(head)):
        out["code"], out["found"]["code"] = codes[0], {"page": pages[0]["page_no"], "excerpt": codes[0]}
    if "title" not in out and "code" in out:  # unlabelled title: the heading line just above the course code
        for p in pages[:2]:
            lines = [x.strip() for x in p["text"].splitlines() if x.strip()]
            at = next((i for i, x in enumerate(lines) if out["code"] in x), None)
            prev = lines[at - 1] if at else ""
            if prev and 6 <= len(prev) <= 150 and sum(ch.isupper() for ch in prev) >= 0.6 * sum(ch.isalpha() for ch in prev):
                out["title"], out["found"]["title"] = _title(prev.replace(" : ", ": ")), {"page": p["page_no"], "excerpt": prev[:160]}
                break
    if "title" not in out and "code" in out:  # web page heading "E13 Business Analytics Essentials 26BB1314E"
        rx = rf"([A-Z][A-Za-z&,:+'’ \-]{{5,100}}?)\s*[(·|]?\s*{re.escape(out['code'])}"
        if m := re.search(rx, pages[0]["text"][:600]):
            val = re.sub(r"^(?:[A-Z]{0,3}\d+\s+)", "", _clean(m.group(1)))
            if len(val.split()) >= 2:
                out["title"], out["found"]["title"] = val, {"page": pages[0]["page_no"], "excerpt": _clean(m.group(0))[:160]}
    if "credits" in out:
        out["credits"] = float(out["credits"])
        if out["credits"] > 12:  # implausible: usually OCR reading the colon as a digit ("Credits : 3" -> "23")
            del out["credits"], out["found"]["credits"]
    weeks = [int(w) for w in re.findall(r"\bWeek\s*[-:]?\s*(\d{1,2})\b", "\n".join(p["text"] for p in pages), re.I) if 0 < int(w) <= 52]
    if len(set(weeks)) >= 4:
        out["weeks"] = max(weeks)
    for p in [p for p in pages[:8] if p.get("method") != "ocr"]:  # scanned tables are too noisy to trust row by row
        if cos := outcomes(p["text"]):
            out["outcomes"], out["found"]["outcomes"] = cos, {"page": p["page_no"], "excerpt": f"{len(cos)} course outcomes"}
            break
    text_pages = [p for p in pages if p.get("method") != "ocr"]
    if "outcomes" not in out and text_pages:  # other layouts: the outline parser's CO reading, if its statements look real
        cos = [{"code": o["code"], "text": o["text"], "btl": o.get("btl"), "pos": []} for o in parse_outline(text_pages)["outcomes"]
               if len(re.findall(r"[A-Za-z]{3,}", o.get("text") or "")) >= 3]
        if cos:
            out["outcomes"], out["found"]["outcomes"] = cos, {"page": None, "excerpt": f"{len(cos)} course outcomes"}
    out["scanned_pages"] = sum(p.get("method") == "ocr" for p in pages)
    return out


def fill_with_ai(db: Session, tenant_id, pages: list[dict], got: dict) -> bool:
    """Ask the model only for what the rules missed (code, title, credits, L-T-P-S, weeks). Returns True if it ran."""
    missing = [f for f in ("code", "title", "credits", "ltps") if not got.get(f)]  # weeks come from the outline later: no paid call for it alone
    if not missing:
        return False
    try:
        r = gateway.generate(db, tenant_id=tenant_id, template="extract", purpose="intake:details", inputs={"fields": missing},
                             spans=[{"id": f"page-{p['page_no']}", "text": p["text"][:6000]} for p in pages[:4]])
    except gateway.AiUnavailable:
        return False
    course = (r.data or {}).get("course") or {}
    for f in missing:
        c = course.get(f) or {}
        val = str(c.get("value") or "").strip()
        if not val:
            continue
        try:
            got[f] = float(val) if f == "credits" else int(val) if f == "weeks" else val.upper() if f == "code" else val
        except ValueError:
            continue
        got["found"][f] = {"page": c.get("page"), "excerpt": f"read by AI: {(c.get('excerpt') or '')[:120]}"}
    return True
