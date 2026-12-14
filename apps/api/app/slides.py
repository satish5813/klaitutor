"""Slide layout engine and QA. One geometry drives the web preview, PPTX export and print/PDF.

Units are inches on a 13.333 x 7.5 (16:9) page; font sizes are points. Text fit is estimated from character
widths, so a slide that "fits" here can still be checked by the browser's own overflow measurement in the studio."""
import math
import re

W, H = 13.333, 7.5
FAMILIES = ("objectives", "comparison", "worked_calculation", "annotated_code", "table", "practice", "recap", "references")
MIN_FONT = {"body": 16, "code": 14, "meta": 10}
TITLE = {"role": "title", "x": 0.6, "y": 0.35, "w": 12.1, "h": 1.0, "font": 32, "bold": True}
FOOTER = {"role": "sources", "x": 0.6, "y": 6.95, "w": 12.1, "h": 0.4, "font": 11, "cls": "meta"}
BODY = {"x": 0.8, "y": 1.55, "w": 11.7, "h": 5.2, "font": 24}
MEDIA = {"x": 8.7, "y": 1.55, "w": 4.0, "h": 4.6}
_TELUGU = re.compile(r"[ఀ-౿]")


def _em(text: str, mono: bool) -> float:
    if mono:
        return 0.6
    return 0.6 if _TELUGU.search(text) else 0.5


def _lines(text: str, width_in: float, font: float, mono=False) -> int:
    per_line = max(1, int(width_in * 72 / (font * _em(text, mono))))
    return sum(max(1, math.ceil(len(part) / per_line)) for part in str(text).split("\n"))


def _height(el: dict, font: float) -> float:
    lh = font * 1.25 / 72
    mono = el.get("mono", False)
    if el["kind"] == "table":
        rows = el["rows"]
        cols = max(len(r) for r in rows) if rows else 1
        cw = el["w"] / cols
        return sum(max(_lines(str(c), cw - 0.1, font) for c in r) * lh + 0.12 for r in rows)
    items = el["items"] if el["kind"] == "list" else [el["text"]]
    gap = 0.35 * font / 72 if el["kind"] == "list" else 0
    return sum(_lines(t, el["w"] - (0.35 if el["kind"] == "list" else 0), font, mono) * lh + gap for t in items)


def fit(el: dict) -> tuple[dict, list[dict]]:
    """Shrink text to fit its box down to the minimum size; report clipping or too-small text."""
    cls = el.get("cls", "code" if el.get("mono") else "body")
    font, floor = el["font"], MIN_FONT[cls]
    while _height(el, font) > el["h"] and font - 2 >= floor:
        font -= 2
    el = {**el, "font": font}
    issues = []
    if _height(el, font) > el["h"]:
        issues.append({"code": "clipping", "severity": "error", "role": el["role"],
                       "message": f"{el['role']} overflows its box even at {font}pt; shorten the text or split the slide"})
    if font < floor:
        issues.append({"code": "small_text", "severity": "error", "role": el["role"], "message": f"{el['role']} below {floor}pt"})
    return el, issues


def _overlap(a, b) -> bool:
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def layout(slide: dict, media: dict | None = None) -> dict:
    """Place a slide's content. `media` maps approved image keys to URLs; anything else is broken media."""
    fam = slide.get("layoutId")
    issues: list[dict] = []
    if fam not in FAMILIES:
        return {"elements": [], "issues": [{"code": "unknown_layout", "severity": "error", "role": "slide", "message": f"unknown layout {fam}"}]}
    blocks = [str(b) for b in slide.get("blocks") or []]
    els = [{**TITLE, "kind": "text", "text": slide.get("title", "")}]
    body = dict(BODY)
    if img := slide.get("image"):
        if fam not in ("objectives", "practice", "recap", "references"):
            issues.append({"code": "collision", "severity": "error", "role": "image", "message": f"layout {fam} has no free media area"})
        else:
            body["w"] = MEDIA["x"] - body["x"] - 0.3
            url = (media or {}).get(img.get("asset_key"))
            if not url:
                issues.append({"code": "broken_media", "severity": "error", "role": "image",
                               "message": "image is missing or not an approved illustrative asset"})
            if not img.get("alt"):
                issues.append({"code": "missing_alt", "severity": "error", "role": "image", "message": "image needs alt text"})
            els.append({**MEDIA, "role": "image", "kind": "image", "src": url, "alt": img.get("alt", "")})
    if fam in ("objectives", "practice", "recap", "references"):
        els.append({**body, "role": "body", "kind": "list", "items": blocks, "numbered": fam == "references"})
    elif fam == "worked_calculation":
        els.append({**body, "role": "steps", "kind": "list", "items": [str(s) for s in slide.get("steps") or blocks], "numbered": True, "font": 22})
    elif fam == "comparison":
        L, R = slide.get("left") or blocks[:1], slide.get("right") or blocks[1:2]
        for role, x, side in (("left", 0.6, L), ("right", 6.85, R)):
            head = side[0] if side else ""
            els.append({"role": f"{role}_head", "kind": "text", "x": x, "y": 1.55, "w": 5.9, "h": 0.7, "font": 26, "bold": True, "text": head})
            els.append({"role": role, "kind": "list", "x": x, "y": 2.35, "w": 5.9, "h": 4.4, "font": 22, "items": list(side[1:])})
    elif fam == "annotated_code":
        els.append({"role": "code", "kind": "text", "mono": True, "x": 0.6, "y": 1.55, "w": 7.6, "h": 4.6, "font": 18, "text": slide.get("code", "")})
        els.append({"role": "notes", "kind": "list", "x": 8.5, "y": 1.55, "w": 4.2, "h": 4.6, "font": 20, "items": blocks})
    elif fam == "table":
        tables = [t for t in (slide.get("table"), slide.get("table2")) if t]
        tw = 12.1 if len(tables) < 2 else 5.9
        for i, t in enumerate(tables):
            els.append({"role": f"table{i + 1}", "kind": "table", "x": 0.6 + i * 6.25, "y": 1.55, "w": tw, "h": 4.3, "font": 20, "rows": t})
        if blocks:
            els.append({"role": "caption", "kind": "list", "x": 0.6, "y": 6.0, "w": 12.1, "h": 0.85, "font": 20, "items": blocks})
    refs = slide.get("sources") or slide.get("citationIds") or []
    if refs:
        els.append({**FOOTER, "kind": "text", "text": "Source: " + "; ".join(map(str, refs))})
    placed = []
    for el in els:
        if el["kind"] == "image":
            placed.append(el)
            continue
        el, iss = fit(el)
        placed.append(el)
        issues += iss
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            if _overlap(a, b):
                issues.append({"code": "collision", "severity": "error", "role": f"{a['role']}/{b['role']}", "message": "boxes overlap"})
        if a["x"] < 0 or a["y"] < 0 or a["x"] + a["w"] > W + 1e-6 or a["y"] + a["h"] > H + 1e-6:
            issues.append({"code": "off_page", "severity": "error", "role": a["role"], "message": "box extends past the page"})
    if not (slide.get("speakerNotes") or "").strip():
        issues.append({"code": "missing_notes", "severity": "warning", "role": "slide", "message": "no speaker notes"})
    if not refs:
        issues.append({"code": "missing_source", "severity": "warning", "role": "slide", "message": "no source reference"})
    return {"elements": placed, "issues": issues}


def errors(result: dict) -> list[dict]:
    return [i for i in result["issues"] if i["severity"] == "error"]


if __name__ == "__main__":
    ok = layout({"title": "INNER vs LEFT", "layoutId": "comparison", "left": ["INNER", "matches"], "right": ["LEFT", "all left rows"],
                 "speakerNotes": "x", "sources": ["s"]})
    assert not errors(ok), ok["issues"]
    long = layout({"title": "t", "layoutId": "recap", "blocks": ["word " * 400], "speakerNotes": "x", "sources": ["s"]})
    assert {i["code"] for i in errors(long)} == {"clipping"}
    bad = layout({"title": "t", "layoutId": "table", "image": {"asset_key": "x"}, "speakerNotes": "x"})
    assert {"collision"} <= {i["code"] for i in errors(bad)}
    print("ok")
