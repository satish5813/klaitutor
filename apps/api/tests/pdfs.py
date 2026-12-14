import io

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def make_pdf(pages: list[str], password: str | None = None) -> bytes:
    w = PdfWriter()
    add = getattr(w, "add_object", None) or w._add_object
    font = add(DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for text in pages:
        page = w.add_blank_page(612, 792)
        if text:
            page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            body = " ".join(f"({ln.replace('(', '').replace(')', '')}) Tj T*" for ln in text.split("\n"))
            s = DecodedStreamObject()
            s.set_data(f"BT /F1 11 Tf 50 750 Td 14 TL {body} ET".encode())
            page[NameObject("/Contents")] = add(s)
    if password:
        w.encrypt(password)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def columns_pdf(lines: list[list[tuple[int, str]] | str]) -> bytes:
    """One page; each line is plain text or (x, text) cells placed at x points, like a table in a real handout."""
    w = PdfWriter()
    add = getattr(w, "add_object", None) or w._add_object
    font = add(DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")}))
    page = w.add_blank_page(612, 792)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    ops = []
    for i, ln in enumerate(lines):
        y = 750 - 14 * i
        for x, t in ([(40, ln)] if isinstance(ln, str) else ln):
            ops.append(f"BT /F1 10 Tf {x} {y} Td ({t.replace('(', '[').replace(')', ']')}) Tj ET")
    s = DecodedStreamObject()
    s.set_data(" ".join(ops).encode("latin-1"))
    page[NameObject("/Contents")] = add(s)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()
