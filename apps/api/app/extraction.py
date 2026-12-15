"""Deterministic source extraction. Treats every document as untrusted data."""
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from html import unescape
from html.parser import HTMLParser

from pypdf import PdfReader
from pypdf.errors import PdfReadError

LOW_TEXT = 20
MAX_UNZIPPED = 200 * 1024 * 1024
CODE_RE = re.compile(r"\b\d{2}[A-Z]{2,4}\d{3,4}[A-Z]?\b")
SUPPORTED_TEXT = (".txt", ".md", ".csv")
HTML_EXT = (".html", ".htm")
OCR_TIMEOUT_S = 60


def ocr_available() -> bool:
    return bool(shutil.which("pdftoppm") and shutil.which("tesseract"))


def ocr_page(data: bytes, page_no: int, lang: str = "eng") -> str:
    """Text of one scanned PDF page: render it (pdftoppm, 300 dpi) and recognise it (tesseract). Local tools, no network;
    the temporary files are removed straight after."""
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, "in.pdf"), os.path.join(tmp, "page")
        with open(src, "wb") as fh:
            fh.write(data)
        subprocess.run(["pdftoppm", "-f", str(page_no), "-l", str(page_no), "-r", "300", "-gray", "-png", "-singlefile", src, out],
                       capture_output=True, timeout=OCR_TIMEOUT_S, check=True)
        return subprocess.run(["tesseract", out + ".png", "stdout", "-l", lang, "--psm", "6"], capture_output=True,
                              timeout=OCR_TIMEOUT_S, check=True).stdout.decode("utf-8", "ignore")


class Unsafe(Exception):
    pass


def sniff(data: bytes, filename: str) -> str:
    """Return pdf|pptx|docx|text or raise Unsafe for unsupported/unsafe content."""
    name = filename.lower()
    if data[:2] == b"MZ" or data[:4] == b"\x7fELF" or data[:4] == b"\xcf\xfa\xed\xfe":
        raise Unsafe("executable content")
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise Unsafe("corrupt archive")
        names = z.namelist()
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
            raise Unsafe("archive expands beyond the safe limit")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise Unsafe("contains macros")
        if "ppt/presentation.xml" in names:
            return "pptx"
        if "word/document.xml" in names:
            return "docx"
        raise Unsafe("unsupported archive type")
    head = data[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if (name.endswith(HTML_EXT) or head.startswith((b"<!doctype html", b"<html"))) and b"\x00" not in data[:4096]:
        try:
            data.decode("utf-8")
            return "html"
        except UnicodeDecodeError:
            raise Unsafe("HTML file is not UTF-8")
    if name.endswith(SUPPORTED_TEXT) and b"\x00" not in data[:4096]:
        try:
            data.decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            raise Unsafe("text file is not UTF-8")
    raise Unsafe("unsupported file type")


def _tables(text: str) -> list[list[list[str]]]:
    """Naive table detection: consecutive lines split by | or runs of 2+ spaces into >=2 cells."""
    tables, cur = [], []
    for line in text.splitlines():
        cells = [c.strip() for c in (line.split("|") if "|" in line else re.split(r"\s{2,}", line.strip()))]
        cells = [c for c in cells if c]
        if len(cells) >= 2:
            cur.append(cells)
        else:
            if len(cur) >= 2:
                tables.append(cur)
            cur = []
    if len(cur) >= 2:
        tables.append(cur)
    return tables


HEADER_WORDS = re.compile(r"^(week|wk|topics?|syllabus|co|course outcomes?|statement|unit|module|session|s\.? ?no\.?|sl\.? ?no\.?|#|hours?|hrs|"
                          r"btl|bloom'?s?|level|lecture|contents?|practical|outcomes?|title|description|duration|periods|mapping)\b", re.I)
KEY_RE = re.compile(r"^(w\d{1,2}\b|week\s*\d+|wk\s*\d+|co\s*-?\s*\d+|\d{1,3}\.?$|\d{1,3}\s|unit\b|module\b|session\b|lecture\b|[ivx]{1,5}\.?$)", re.I)
PAGE_FOOTER = re.compile(r"^page \d+( of \d+)?$", re.I)


def _segments(line: str) -> list[tuple[int, str]]:
    """Text runs separated by two or more spaces, with their column offset (layout-mode text)."""
    return [(m.start(), m.group()) for m in re.finditer(r"\S+(?: \S+)*", line)]


def layout_tables(lines: list[tuple[int, str]]) -> list[tuple[int, list[list[str]]]]:
    """Rebuild tables from layout-preserving text: a header line fixes the column offsets, a line whose first column
    holds a key (W1, Week 2, 3, CO1, Unit II) starts a row, and other lines are wrapped text added to their columns.
    Returns (page_no of the header, rows). Tables may continue across pages."""
    out, cols, rows, page0 = [], None, [], 0

    def close():
        if cols and len(rows) >= 2:
            out.append((page0, [[re.sub(r"\s+", " ", c).strip() for c in r] for r in rows]))

    for page_no, line in lines:
        if not line.strip() or PAGE_FOOTER.match(line.strip()):
            continue
        segs = _segments(line)
        header = (len(segs) >= 2 and not KEY_RE.match(segs[0][1]) and all(len(t) <= 40 for _, t in segs)
                  and sum(bool(HEADER_WORDS.match(t)) for _, t in segs) >= 2)
        if header:
            close()
            cols, rows, page0 = [st for st, _ in segs], [[t for _, t in segs]], page_no
            continue
        if cols is None:
            continue
        if len(segs) == 1 and segs[0][0] <= cols[0] + 3 and len(rows) > 1 and not KEY_RE.match(segs[0][1]):
            close()  # a lone line in the key column that is not a key is a heading or prose after the table
            cols, rows = None, []
            continue
        cells = [""] * len(cols)
        for st, t in segs:
            i = max([k for k, c in enumerate(cols) if c <= st + 3] or [0])
            cells[i] = f"{cells[i]} {t}".strip()
        if cells[0] and KEY_RE.match(cells[0]):
            rows.append(cells)
        else:
            last = rows[-1]
            for i, t in enumerate(cells):
                if t:
                    last[i] = f"{last[i]}{t}" if last[i].endswith("-") else f"{last[i]} {t}".strip()
    close()
    return out


class _Html(HTMLParser):
    """Text and tables from an HTML page. Scripts, styles and links are ignored; nothing is fetched."""
    SKIP = {"script", "style", "noscript", "svg", "template", "head"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "header", "footer", "nav", "aside",
             "main", "ul", "ol", "dt", "dd", "blockquote", "pre", "figure", "figcaption", "summary", "details", "a"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.line, self.skip, self.tables = [], "", 0, []

    def flush(self):
        if self.line.strip():
            self.blocks.append(("line", re.sub(r"\s+", " ", self.line).strip()))
        self.line = ""

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif self.tables and tag == "tr":
            self.tables[-1].append([])
        elif self.tables and tag in ("td", "th") and self.tables[-1]:
            self.tables[-1][-1].append("")
        elif tag == "table":
            self.flush()
            self.tables.append([])
        elif tag in self.BLOCK or (tag == "span" and re.search(r"\b(chip|badge|pill|tag)s?\b", dict(attrs).get("class") or "")):
            self.flush()  # fact chips ("LTPS 0-0-6-0", "2 credits") are separate items, not one run-on line
            if tag == "li":
                self.line = "- "

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "table" and self.tables:
            rows = [[re.sub(r"\s+", " ", c).strip() for c in r] for r in self.tables.pop() if any(c.strip() for c in r)]
            if rows:
                self.blocks.append(("table", rows))
        elif tag in self.BLOCK and not self.tables:
            self.flush()

    def handle_data(self, data):
        if self.skip:
            return
        if self.tables and self.tables[-1] and self.tables[-1][-1]:
            self.tables[-1][-1][-1] += data
        elif not self.tables:
            self.line += data


def html_pages(text: str, size: int = 3000) -> list[dict]:
    h = _Html()
    h.feed(text)
    h.close()
    h.flush()
    pages, buf, tabs = [], [], []
    for kind, val in h.blocks:
        lines = [val] if kind == "line" else [" | ".join(c for c in r if c) for r in val]
        if kind == "table":
            tabs.append(val)
        buf += lines
        if sum(len(x) for x in buf) >= size:
            pages.append(("\n".join(buf), tabs))
            buf, tabs = [], []
    if buf or not pages:
        pages.append(("\n".join(buf), tabs))
    return [_page(i, t) | {"tables": tb} for i, (t, tb) in enumerate(pages, 1)]


def _page(no: int, text: str, has_images: bool = False) -> dict:
    text = text.replace("\x00", "").strip()
    flags, method = [], "text"
    if len(text) < LOW_TEXT:
        if has_images:
            flags += ["low_text_scan", "ocr_unavailable"]  # OCR adapter not installed; staff can type a correction
            method = "none"
        else:
            flags.append("blank_page")
    return {"page_no": no, "text": text, "method": method, "flags": flags, "tables": _tables(text)}


def _xml_text(xml: str, tag: str) -> str:
    return unescape(" ".join(re.findall(rf"<{tag}[^>]*>([^<]*)</{tag}>", xml)))


def _ocr(data: bytes, pages: list[dict], limit: int | None) -> None:
    """Fill scanned pages with OCR text when the local OCR tools exist. OCR pages stay flagged for a human check."""
    if not ocr_available():
        return
    for pg in [p for p in pages if "low_text_scan" in p["flags"]][:limit]:
        try:
            text = ocr_page(data, pg["page_no"]).replace("\x00", "").strip()
        except (subprocess.SubprocessError, OSError):
            continue
        if len(text) >= LOW_TEXT:
            pg.update(text=text, method="ocr", flags=["ocr_check_text"], tables=_tables(text))


def extract(data: bytes, kind: str, ocr_limit: int | None = None) -> tuple[list[dict], list[str]]:
    if kind == "pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted and not reader.decrypt(""):
                return [], ["password_protected"]
            pages, layout = [], []
            for i, pg in enumerate(reader.pages, 1):
                res = pg.get("/Resources") or {}
                xobj = res.get("/XObject") if hasattr(res, "get") else None
                pages.append(_page(i, pg.extract_text() or "", bool(xobj)))
                try:
                    layout += [(i, ln) for ln in (pg.extract_text(extraction_mode="layout") or "").splitlines()]
                except Exception:
                    pass
            found = layout_tables(layout)
            if found:
                for pg in pages:
                    pg["tables"] = [rows for no, rows in found if no == pg["page_no"]]
            _ocr(data, pages, ocr_limit)
            return pages, []
        except (PdfReadError, ValueError, KeyError) as e:
            if "password" in str(e).lower() or "encrypt" in str(e).lower():
                return [], ["password_protected"]
            return [], ["unreadable_pdf"]
    if kind == "pptx":
        z = zipfile.ZipFile(io.BytesIO(data))
        slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                        key=lambda n: int(re.findall(r"\d+", n)[-1]))
        return [_page(i, _xml_text(z.read(n).decode("utf-8", "ignore"), "a:t")) for i, n in enumerate(slides, 1)], []
    if kind == "docx":
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", "ignore")
        paras = [_xml_text(p, "w:t") for p in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S)]
        return _chunk("\n".join(p for p in paras if p)), []
    if kind == "html":
        return html_pages(data.decode("utf-8")), []
    return _chunk(data.decode("utf-8")), []


def _chunk(text: str, size: int = 3000) -> list[dict]:
    parts = text.split("\f") if "\f" in text else [text[i:i + size] for i in range(0, max(len(text), 1), size)]
    return [_page(i, p) for i, p in enumerate(parts, 1)]


def course_code_flags(pages: list[dict], expected: str) -> list[str]:
    found = set()
    for p in pages:
        found |= set(CODE_RE.findall(p["text"]))
    if not found:
        return []
    if expected not in found:
        return [f"course_code_conflict:{','.join(sorted(found))}"]
    if len(found) > 1:
        return [f"multiple_course_codes:{','.join(sorted(found))}"]
    return []
