"""Minimal text-only PDF writer (stdlib). Enough for plain report exports: one font, wrapped lines, page breaks."""
import textwrap

W, H, M, LEAD, SIZE, WRAP, PER_PAGE = 595, 842, 50, 14, 10, 95, 52


def _esc(s: str) -> str:
    s = s.encode("latin-1", "replace").decode("latin-1")  # core fonts are Latin-1; other scripts become "?"
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text_pdf(title: str, lines: list[str]) -> bytes:
    wrapped = [title, ""] + [w for ln in lines for w in (textwrap.wrap(ln, WRAP) or [""])]
    pages = [wrapped[i:i + PER_PAGE] for i in range(0, len(wrapped), PER_PAGE)] or [[title]]
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for n, page in enumerate(pages):
        body = f"BT /F1 {SIZE} Tf {LEAD} TL {M} {H - M} Td " + " ".join(f"({_esc(ln)}) Tj T*" for ln in page)
        body += f" ET BT /F1 8 Tf {W - M - 40} 25 Td (Page {n + 1} of {len(pages)}) Tj ET"
        objs.append(f"<< /Length {len(body.encode('latin-1'))} >>\nstream\n{body}\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Resources << /Font << /F1 3 0 R >> >> /Contents {len(objs)} 0 R >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{x:010d} 00000 n \n".encode() for x in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


if __name__ == "__main__":
    import io

    from pypdf import PdfReader

    pdf = text_pdf("Report (demo)", [f"Line {i} with (parens) and a long tail " * 3 for i in range(120)])
    r = PdfReader(io.BytesIO(pdf))
    assert len(r.pages) == 5 and "Report (demo)" in r.pages[0].extract_text() and "Line 119" in r.pages[-1].extract_text()
    print("pdf ok", len(pdf))
