"""Topic material taken from the course page itself, with no model: notes, slides, mind map and questions.

The course page is a self-learning page: each numbered section has a big idea, an analogy, a business case, the teaching
text with formulas, runnable code with verified output, worked examples, common mistakes and a quick check with its key;
each module ends with a Concept Check (CO, Bloom level, hints, full solution, rubric). `parse` reads those blocks;
`material` turns the sections of one topic (from the course map, see coursemap.py) into the shape authored.load saves,
with origin "course_page" so builds never replace it. The page is untrusted data: only text is kept, never markup.
Run: python -m app.coursepage VERSION_ID PAGE.html [ACTOR_ID]"""
import html
import json
import re
import sys
import urllib.parse
import uuid
from html.parser import HTMLParser

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import authored, gaps, slides
from app.models import CourseVersion, KnowledgeNode, Outcome

VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "col", "area", "base", "embed", "param", "track"}
SKIP = {"script", "style", "button", "textarea", "svg", "canvas"}


class El:
    __slots__ = ("attrs", "kids", "parent", "tag")

    def __init__(self, tag: str, attrs: dict, parent=None):
        self.tag, self.attrs, self.kids, self.parent = tag, attrs, [], parent

    @property
    def cls(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def walk(self):
        for k in self.kids:
            if isinstance(k, El):
                yield k
                yield from k.walk()

    def find(self, c: str | None = None, tag: str | None = None):
        return next(self.all(c, tag), None)

    def all(self, c: str | None = None, tag: str | None = None):
        return (e for e in self.walk() if (c is None or c in e.cls) and (tag is None or e.tag == tag))

    def raw(self) -> str:
        return "".join(k if isinstance(k, str) else k.raw() for k in self.kids)

    def markup(self) -> str:
        attrs = "".join(f' {k}="{html.escape(v or "", quote=True)}"' for k, v in self.attrs.items() if not k.lower().startswith("on"))
        inner = "".join(html.escape(k, quote=False) if isinstance(k, str) else k.markup() for k in self.kids)
        return f"<{self.tag}{attrs}>{inner}</{self.tag}>"

    def text(self) -> str:
        out = []
        for k in self.kids:
            if isinstance(k, str):
                out.append(k)
            elif k.tag not in SKIP:
                out.append((" " if k.tag in ("p", "li", "div", "br", "td", "th", "tr") else "") + k.text())
        return tex(re.sub(r"\s+", " ", "".join(out)).strip())


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = El("root", {})

    def handle_starttag(self, tag, attrs):
        el = El(tag, dict(attrs), self.cur)
        self.cur.kids.append(el)
        if tag not in VOID:
            self.cur = el

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def tree(html: str) -> El:
    t = _Tree()
    t.feed(html)
    return t.root


def tex(s: str) -> str:
    """Keeps the page's LaTeX for the browser to typeset (KaTeX): display maths as \\[...\\], inline as \\(...\\)."""
    return re.sub(r"\$\$(.+?)\$\$", lambda m: "\\[" + m[1].strip() + "\\]", s, flags=re.S)


def _strip(s: str, *heads: str) -> str:
    for h in heads:
        s = re.sub(rf"^\s*{re.escape(h)}\s*[·:.]?\s*", "", s)
    return s.strip()


def _table(t: El) -> dict:
    rows = [[c.text() for c in tr.kids if isinstance(c, El) and c.tag in ("td", "th")] for tr in t.all(tag="tr")]
    rows = [r for r in rows if any(r)]
    head = rows[0] if rows else []
    return {"title": "", "columns": head, "rows": rows[1:]}


def _code(el: El) -> dict:
    ed, flow, out = el.find("pyc-ed"), el.find("pyc-flow"), el.find("pyc-exp")
    try:
        steps = json.loads(flow.attrs.get("data-flow") or "[]") if flow else []
    except ValueError:
        steps = []
    return {"kind": "code", "language": {"py": "python", "sql": "sql"}.get(el.attrs.get("data-lang", ""), el.attrs.get("data-lang", "")),
            "code": (ed.raw() if ed else "").strip("\n"), "flow": [str(x) for x in steps], "output": (out.raw() if out else "").strip("\n")}


def _checks(el: El) -> list[dict]:
    out = []
    for qq in el.all("qq"):
        qs, why = qq.find("qs"), qq.find("qwhy")
        opts = [next((s for s in b.kids if isinstance(s, El) and s.tag == "span" and "ql" not in s.cls), b).text() for b in qq.all("qo")]
        out.append({"stem": _strip(qs.text() if qs else "", *[f"Q{i}" for i in range(1, 9)]), "options": opts, "answer": int(qq.attrs.get("data-a", -1)),
                    "media": _media(qq), "why": why.text() if why else ""})
    return out


# the HTML parser lower-cases names; SVG as an image is XML and needs them back
CASE = {x.lower(): x for x in ("viewBox", "preserveAspectRatio", "linearGradient", "radialGradient", "gradientUnits", "gradientTransform",
                               "textPath", "foreignObject", "clipPath", "markerWidth", "markerHeight", "refX", "refY", "markerUnits",
                               "patternUnits", "textLength", "lengthAdjust", "stdDeviation", "baseProfile")}


def _figures(k: El) -> list[dict]:
    out = []
    for e in [k, *k.walk()]:
        cap = (e.attrs.get("aria-label") or e.attrs.get("alt") or "").strip()
        if e.tag == "svg" and not any(a.tag == "svg" for a in _up(e)):
            svg = re.sub(r"<(/?)(\w+)|\s(\w+)=\"", lambda m: f"<{m[1]}{CASE.get(m[2], m[2])}" if m[2] else f' {CASE.get(m[3], m[3])}="', e.markup())
            if "xmlns=" not in svg[:200]:
                svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
            out.append({"kind": "figure", "src": "data:image/svg+xml;charset=utf-8," + urllib.parse.quote(svg), "caption": cap})
        elif e.tag == "img" and str(e.attrs.get("src", "")).startswith("data:image/"):
            out.append({"kind": "figure", "src": e.attrs["src"], "caption": cap})
    return out


def _media(k: El) -> list[dict]:
    return [{"src": f["src"], "alt": f["caption"]} for f in _figures(k)]


def _stem_media(q: dict) -> dict:
    return {"media": q["media"]} if q.get("media") else {}


def _up(e: El):
    while (e := e.parent) is not None:
        yield e


def section(el: El) -> dict:
    """One numbered course-page section, its blocks in page order."""
    h2 = el.find(tag="h2")
    s = {"ref": (h2.attrs.get("data-s") if h2 else "") or (h2.text() if h2 else ""), "cid": el.attrs.get("data-cid", ""), "big_idea": "", "analogy": "",
         "case": None, "ask": [], "blocks": [], "mistakes": [], "checks": []}
    for k in el.kids:
        if isinstance(k, str):
            if t := tex(re.sub(r"\s+", " ", k)).strip():
                s["blocks"].append({"kind": "formula" if "$$" in k or "\\[" in k else "p", "text": t})
            continue
        c = k.cls
        if "qcheck" not in c and (figs := _figures(k)):  # drawn diagrams are kept as pictures; the browser shows them as images, so nothing in them runs
            s["blocks"] += figs
            if k.tag in ("svg", "img"):
                continue
        if k.tag == "h2" or "lpath" in c or k.tag in SKIP:
            continue
        if "keyidea" in c:
            p = next((x for x in k.kids if isinstance(x, El) and x.tag == "p"), None)
            s["big_idea"] = p.text() if p else ""
            s["analogy"] = _strip(k.find("analogy").text(), "Think of it like this") if k.find("analogy") else ""
        elif "bizcase" in c:
            kh, bill = k.find("kh"), k.find("bill")
            industry = _strip(kh.text().replace(bill.text() if bill else "", ""), "₹", "In the business") if kh else ""
            parts = {}
            grid = k.find("bgrid")
            for d in (x for x in (grid.kids if grid else []) if isinstance(x, El)):
                b, p = d.find(tag="b"), d.find(tag="p")
                if b and p:
                    parts[b.text().lower()] = p.text()
            s["case"] = {"industry": industry, "who": k.find("bwho").text() if k.find("bwho") else "", "illustrative": bill is not None,
                         "situation": parts.get("the situation", ""), "helps": parts.get("how this concept helps", ""),
                         "decision": parts.get("decision and value", "")}
            s["ask"] = [li.text() for li in (k.find("bask").all(tag="li") if k.find("bask") else [])]
        elif "pitfalls" in c:
            s["mistakes"] = [li.text() for li in k.all(tag="li")]
        elif "qcheck" in c:
            s["checks"] = _checks(k)
        elif "pyc" in c:
            s["blocks"].append(_code(k))
        elif "viz" in c:
            vt, inf = k.find("vt"), k.find("vinf")
            if inf:
                s["blocks"].append({"kind": "visual", "title": vt.text() if vt else "", "text": _strip(inf.text(), "What to infer")})
        elif "worked" in c:
            s["blocks"].append({"kind": "worked", "text": " ".join(p.text() for p in k.all(tag="p")) or _strip(k.text(), "✎", "Worked example")})
        elif "tw" in c or k.tag == "table":
            t = k if k.tag == "table" else k.find(tag="table")
            if t:
                s["blocks"].append({"kind": "table", **_table(t)})
        elif k.tag in ("ul", "ol"):
            s["blocks"].append({"kind": "list", "items": [li.text() for li in k.all(tag="li")]})
        elif t := k.text():
            s["blocks"].append({"kind": "p", "text": t})
    return s


def _outcomes(lo: El) -> list[dict]:
    rows = []
    for tr in lo.all(tag="tr"):
        cells = [c.text() for c in tr.kids if isinstance(c, El) and c.tag == "td"]
        if len(cells) >= 3 and (m := re.match(r"L(\d)", cells[2])):
            rows.append({"text": cells[0], "co": cells[1], "btl": int(m[1])})
    return rows


def _concept_check(q: El) -> dict:
    qh = q.find("qh")
    chips = {("co" if "co" in c.cls else "bl"): c.text() for c in (qh.all("chip") if qh else [])}
    title = next((x.text() for x in (qh.kids if qh else []) if isinstance(x, El) and x.tag == "span" and "chip" not in x.cls), "")
    stem = " ".join(p.text() for p in q.kids if isinstance(p, El) and p.tag == "p")
    opts_el = next((x for x in q.kids if isinstance(x, El) and "opts" in x.cls), None)
    sol = q.find("full-sol")
    rub = sol.find("rub") if sol else None
    solution = " ".join(p.text() for p in (sol.kids if sol else []) if isinstance(p, El) and p.tag == "p")
    code = q.find("pyc")
    if code and (out := _code(code)["output"]):
        solution += f" Expected output: {out}"
    m = re.match(r"L(\d)", chips.get("bl", ""))
    item = {"id": q.attrs.get("id", ""), "co": chips.get("co"), "btl": int(m[1]) if m else 3, "title": _strip(title, *[f"Q{i}" for i in range(1, 12)]),
            "stem": stem, "media": _media(q), "options": [li.text() for li in opts_el.all(tag="li")] if opts_el else [],
            "hints": [_strip(h.text(), *[f"Hint {i}" for i in range(1, 6)]) for h in q.all("hint")], "solution": solution, "rubric": None}
    if item["options"] and (k := re.match(r"\(?([A-H])[.)]", solution)):
        item["answer"] = "ABCDEFGH".index(k[1])
    if rub:
        rows = [[c.text() for c in tr.kids if isinstance(c, El) and c.tag in ("td", "th")] for tr in rub.all(tag="tr")]
        marks = re.search(r"(\d+)\s*marks", rows[0][0]) if rows else None
        item["rubric"] = {"title": rows[0][0] if rows else "", "marks": int(marks[1]) if marks else 10,
                          "rows": [r for r in rows[2:] if len(r) >= 3 and r[1].endswith("%")]}
    return item


def parse(html: str) -> dict:
    root = tree(html)
    sections = {}
    for c in root.all("concept"):
        s = section(c)
        if s["ref"] and s["ref"] not in sections:
            sections[s["ref"]] = s
    week_lo = {}
    for lo in root.all("lo"):
        rows = _outcomes(lo)
        if rows:  # the n-th outcomes table belongs to week n; its sections carry cid w<n>-c<k>
            week_lo[len(week_lo) + 1] = rows
    checks = [_concept_check(q) for q in root.all("q") if q.attrs.get("id", "").startswith("cc")]
    return {"sections": sections, "outcomes": week_lo, "checks": checks}


WORD = re.compile(r"[a-z][a-z0-9-]{2,}")
STOP = {"the", "and", "for", "with", "that", "this", "from", "into", "are", "what", "which", "how", "you", "your", "its", "not", "does", "per", "one", "each",
        "than", "their", "they", "them", "then", "when", "will", "can", "has", "have", "was", "were", "more", "most", "less", "all", "any", "but", "two"}


def _words(s: str) -> set[str]:
    return {w for w in WORD.findall(s.lower()) if w not in STOP}


def _section_words(s: dict) -> set[str]:
    return _words(" ".join([s["ref"], s["big_idea"], *(b.get("text", "") for b in s["blocks"]), *s["mistakes"]]))


def _week(s: dict) -> int | None:
    m = re.match(r"w(\d+)-", s["cid"])
    return int(m[1]) if m else None


def clause(t: str, n: int) -> str:
    """Shorten to whole clauses (cut at the last ; : or , before n) so a mind-map point never ends mid-phrase."""
    t = t.rstrip("…").strip()
    if len(t) <= n:
        return t
    head = t[:n]
    for sep in ("; ", ": ", " (", ", "):
        k = head.rfind(sep)
        if k >= 35:
            return head[:k].rstrip(" ,;:")
    return head.rsplit(" ", 1)[0] + "…"


def _first(s: str, n: int = 220) -> str:
    m = re.match(r"(.{20,}?[.!?])(\s|$)", s)
    t = m[1] if m else s
    return clause(t, n)


def _fits(sl: dict) -> bool:
    return not slides.errors(slides.layout(sl))


def _slide(sl: dict, out: list):
    """Keep a slide only if it fits; otherwise shorten its bullets to first sentences, then split it in two."""
    if _fits(sl):
        out.append(sl)
        return
    short = {**sl, "blocks": [_first(b, 160) for b in sl.get("blocks") or []]} if sl.get("blocks") else sl
    if _fits(short):
        out.append(short)
    elif len(short.get("blocks") or []) > 1:
        half = len(short["blocks"]) // 2
        _slide({**short, "blocks": short["blocks"][:half]}, out)
        _slide({**short, "title": short["title"] + " (continued)", "blocks": short["blocks"][half:]}, out)


def _slides(node: KnowledgeNode, secs: list[dict], target: list[str], src: str) -> list[dict]:
    out: list[dict] = []
    ref = [src]
    _slide({"title": node.name[:1].upper() + node.name[1:], "layoutId": "objectives", "blocks": target or [s["big_idea"] for s in secs],
            "speakerNotes": "What students will be able to do after this topic. Taken from the course page learning outcomes.", "sources": ref}, out)
    for s in secs:
        name = re.sub(r"^\d+\.\d+\s*", "", s["ref"])
        sref = [f"{src}, section {s['ref']}"]
        _slide({"title": name, "layoutId": "recap", "blocks": [x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", s["big_idea"]) if x],
                "speakerNotes": f"Think of it like this: {s['analogy']}" if s["analogy"] else "The big idea of this section.", "sources": sref}, out)
        if c := s["case"]:
            _slide({"title": f"In the business: {c['industry']}" if c["industry"] else "In the business", "layoutId": "comparison",
                    "left": ["The situation", _first(c["situation"], 260)], "right": ["How this helps", _first(c["helps"], 260)],
                    "speakerNotes": f"{c['who']}. Decision and value: {c['decision']}" + (" (Illustrative scenario.)" if c["illustrative"] else ""),
                    "sources": sref}, out)
        paras = [b["text"] for b in s["blocks"] if b["kind"] in ("p", "formula") and len(b["text"]) > 40]
        if paras:
            _slide({"title": "How it works", "layoutId": "objectives", "blocks": [_first(p, 200) for p in paras[:4]],
                    "speakerNotes": " ".join(paras[:4])[:1500], "sources": sref}, out)
        for b in s["blocks"]:
            if b["kind"] == "table" and b["rows"] and len(b["rows"]) <= 7:
                _slide({"title": f"{name}: at a glance", "layoutId": "table", "table": [b["columns"], *b["rows"]], "blocks": [],
                        "speakerNotes": "Table from the course page.", "sources": sref}, out)
                break
        if code := next((b for b in s["blocks"] if b["kind"] == "code" and b["flow"]), None):
            lines = code["code"].splitlines()
            shown = "\n".join(lines[:14]) + ("\n…" if len(lines) > 14 else "")
            _slide({"title": "In code", "layoutId": "annotated_code", "code": shown, "blocks": code["flow"][:5],
                    "speakerNotes": f"Expected output (verified on the course page):\n{code['output'][:800]}", "sources": sref}, out)
        if ex := next((b for b in s["blocks"] if b["kind"] == "worked"), None):
            steps = [x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", ex["text"]) if x][:6]
            _slide({"title": "Worked example", "layoutId": "worked_calculation", "steps": steps,
                    "speakerNotes": ex["text"][:1500], "sources": sref}, out)
        if s["mistakes"]:
            _slide({"title": "Common mistakes to avoid", "layoutId": "objectives", "blocks": s["mistakes"][:4],
                    "speakerNotes": "From the course page's list of common mistakes.", "sources": sref}, out)
        for q in s["checks"][:1]:
            _slide({"title": "Quick check", "layoutId": "practice", "blocks": [q["stem"], *[f"{'ABCDEFGH'[i]}. {o}" for i, o in enumerate(q["options"])]],
                    "speakerNotes": f"Answer: {'ABCDEFGH'[q['answer']] if q['answer'] >= 0 else '?'}. {q['why']}", "sources": sref}, out)
    asks = [a for s in secs for a in s["ask"]][:4]
    if asks:
        _slide({"title": "Questions a manager should ask", "layoutId": "recap", "blocks": asks, "speakerNotes": "Close by asking the class these.",
                "sources": ref}, out)
    return out


def _mindmap(node: KnowledgeNode, secs: list[dict]) -> dict:
    c = secs[0]["case"] or {}
    blocks = [b for s in secs for b in s["blocks"]]
    flow = [st for b in blocks if b["kind"] == "code" for st in b["flow"]]
    paras = [_first(b["text"], 110) for b in blocks if b["kind"] == "p"]
    worked = [_first(b["text"], 120) for b in blocks if b["kind"] == "worked"]
    branches = [{"label": "What it is", "points": [_first(s["big_idea"], 120) for s in secs]},
                {"label": "What it is used for", "points": [x for x in [_first(c.get("helps", ""), 120), _first(c.get("decision", ""), 120)] if x]},
                {"label": "How it is used", "points": flow[:5] or paras[:4]},
                {"label": "Example", "points": worked[:2] or ([_first(c["situation"], 120)] if c.get("situation") else [])},
                {"label": "Avoid", "points": [_first(m, 110) for s in secs for m in s["mistakes"]][:4]}]
    return {"central": node.name[:1].upper() + node.name[1:], "branches": [b for b in branches if b["points"]]}


def _stage_difficulty(btl: int) -> int:
    return {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 5}.get(btl, 3)


def _quick_items(secs: list[dict], users: dict[str, list[str]], co: str | None, src: str) -> list[dict]:
    """A section's quick-check MCQs, once, linked to every topic taught by that section."""
    out = []
    for s in secs:
        for i, q in enumerate(s["checks"], 1):
            if q["answer"] < 0 or len(q["options"]) < 2:
                continue
            calc = bool(re.search(r"\d", q["stem"])) and sum(bool(re.search(r"\d", o)) for o in q["options"]) >= 2
            btl = 3 if calc else 2  # ponytail: quick checks carry no level on the page; numeric ones count as Apply, the rest as Understand
            out.append({"id": f"CP-{s['cid']}-{i}", "type": "mcq", "btl": btl, "difficulty": btl, "co": co, "knowledge_ids": users[s["ref"]],
                        "dimension": "application" if calc else "conceptual", "stem": {"text": q["stem"], "options": q["options"], **_stem_media(q)},
                        "scoring": {"key": [q["answer"]], "solution": q["why"], "source": f"{src}, section {s['ref']}, quick check Q{i}"}})
    return out


def _check_item(node_id: str, q: dict, src: str) -> tuple[dict | None, dict | None]:
    base = {"id": f"CP-{q['id']}", "btl": q["btl"], "difficulty": _stage_difficulty(q["btl"]), "co": q["co"], "hints": q["hints"],
            "dimension": "conceptual" if q["btl"] <= 2 else "application" if q["btl"] <= 3 else "higher_reasoning"}
    sc = {"solution": q["solution"], "source": f"{src}, Concept Check {q['id']} ({q['title']})"}
    if q["options"] and "answer" in q:
        return {**base, "type": "mcq", "stem": {"text": q["stem"], "options": q["options"], **_stem_media(q)}, "scoring": {**sc, "key": [q["answer"]]}}, None
    rid = f"CP-RUB-{q['id']}"
    r = q["rubric"]
    if r and r["rows"]:
        crit = [{"id": f"c{i}", "text": f"{row[0]}: {row[2]}", "max": round(r["marks"] * float(row[1].rstrip("%")) / 100, 2),
                 "dimension": base["dimension"], "knowledge_id": node_id, "levels": row[2:]} for i, row in enumerate(r["rows"], 1)]
        rub = {"id": rid, "title": r["title"], "criteria": crit}
        marks = r["marks"]
    else:  # the page gives a model solution only: mark against it
        marks = 5
        rub = {"id": rid, "title": f"{q['id']}: compare with the model solution", "criteria": [
            {"id": "c1", "text": "Reaches the same conclusion as the model solution, with the working shown", "max": marks, "dimension": base["dimension"],
             "knowledge_id": node_id}]}
    return {**base, "type": "case", "marks": marks, "rubric_id": rid, "stem": {"text": q["stem"], **_stem_media(q)}, "scoring": sc}, rub


def material(node: KnowledgeNode, secs: list[dict], outcomes: list[dict], checks: list[dict], co_text: str, src: str,
             users: dict[str, list[str]], new_sections: set[str]) -> dict:
    words = _words(node.name + " " + " ".join(s["ref"] + " " + s["big_idea"] for s in secs))
    ranked = sorted(outcomes, key=lambda o: -len(words & _words(o["text"])))
    mine = [o for o in ranked if words & _words(o["text"])][:2] or ranked[:1]
    target = [o["text"] for o in mine]
    s0 = secs[0]
    c = s0["case"] or {}
    refs = ", ".join(s["ref"] for s in secs)
    lesson = {
        "title": node.name[:1].upper() + node.name[1:], "what": " ".join(s["big_idea"] for s in secs), "analogy": s0["analogy"],
        "why": " ".join(x for x in [c.get("helps", ""), c.get("decision", "")] if x), "target": " ".join(target) or co_text,
        "where_used": [f"{s['case']['industry']}: {s['case']['who']}" for s in secs if s["case"]],
        "outcomes": mine, "recap": [s["big_idea"] for s in secs], "mistakes": [{"mistake": m, "fix": ""} for s in secs for m in s["mistakes"]],
        "sections": [{k: v for k, v in s.items() if k not in ("checks", "cid")} for s in secs],
        "illustrative": any((s["case"] or {}).get("illustrative") for s in secs),
    }
    questions = _quick_items([x for x in secs if x["ref"] in new_sections], users, (node.attrs or {}).get("co"), src)
    rubrics = []
    for q in checks:
        it, rub = _check_item(node.external_id, q, src)
        questions.append(it)
        if rub:
            rubrics.append(rub)
    return {"node": node.external_id, "written_by": f"Course page, section {refs}", "retire_drafts": ["AI-", "AU-"], "lesson": lesson,
            "mindmap": _mindmap(node, secs),
            "slides": _slides(node, secs, target, src), "questions": questions, "rubrics": rubrics,
            "source_refs": [{"source": src, "page": None, "note": s["ref"]} for s in secs]}


def assign_checks(page: dict, topics: dict[str, list[str]], names: dict[str, str], fixed: dict[str, str]) -> dict[str, list[dict]]:
    """Each module Concept Check question goes to a topic of its module: the one the course map fixes for it, else the one whose name,
    section titles, big ideas and mistakes share the most words with it (plus the rest of the section text, with less weight)."""
    S = page["sections"]
    by_week = {t: _week(S[refs[0]]) for t, refs in topics.items() if refs and refs[0] in S}
    full = {t: set().union(*(_section_words(S[r]) for r in topics[t])) for t in by_week}
    focus = {t: _words(names.get(t, "") + " " + " ".join(S[r]["ref"] + " " + S[r]["big_idea"] + " " + " ".join(S[r]["mistakes"]) for r in topics[t]))
             for t in by_week}
    out: dict[str, list[dict]] = {t: [] for t in topics}
    for q in page["checks"]:
        if q["id"] in fixed and fixed[q["id"]] in out:
            out[fixed[q["id"]]].append(q)
            continue
        mod = int(re.match(r"cc(\d+)", q["id"])[1])
        cands = [t for t, w in by_week.items() if w in (2 * mod - 1, 2 * mod)]
        qw = _words(q["title"] + " " + q["stem"] + " " + q["solution"])
        best = max(cands, key=lambda t, qw=qw: (3 * len(qw & focus[t]) / max(1, len(focus[t])) ** 0.5 + len(qw & full[t]) / max(1, len(full[t])) ** 0.5,
                                                 -len(out[t])), default=None)
        if best:
            out[best].append(q)
    return out


def load(db: Session, v: CourseVersion, html: str, src: str, actor_id=None, only: set[str] | None = None) -> dict:
    page = parse(html)
    nodes = {n.external_id: n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept"))}
    topics = {t: (n.attrs or {}).get("sections") or [] for t, n in nodes.items()}
    missing = sorted(r for refs in topics.values() for r in refs if r not in page["sections"])
    if missing:
        raise ValueError(f"course map names sections the page does not have: {missing}")
    cos = {o.code: o.text for o in db.scalars(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind == "CO"))}
    fixed = {q: t for t, n in nodes.items() for q in (n.attrs or {}).get("checks") or []}
    checks = assign_checks(page, {t: r for t, r in topics.items() if r}, {t: n.name for t, n in nodes.items()}, fixed)
    users: dict[str, list[str]] = {}
    for t, refs in sorted(topics.items()):
        for r in refs:
            users.setdefault(r, []).append(t)
    done, problems, emitted = {}, [], set()
    for t, refs in sorted(topics.items()):
        if not refs or (only and t not in only):
            continue
        secs = [page["sections"][r] for r in refs]
        node = nodes[t]
        fresh = {r for r in refs if r not in emitted}
        emitted |= fresh
        data = material(node, secs, page["outcomes"].get(_week(secs[0]) or 0, []), checks.get(t, []), cos.get((node.attrs or {}).get("co"), ""), src,
                        users, fresh)
        res = authored.load(db, v, data, actor_id, origin="course_page", prefix="CP")
        done[t] = {"slides": res["slides"], "questions": len(res["questions"])}
        problems += res["problems"]
    return {"topics": done, "problems": problems, "placed": {t: [q["id"] for q in qs] for t, qs in checks.items() if qs},
            "sections": len(page["sections"]), "concept_checks": len(page["checks"]),
            "stages": {s: sum(1 for t in checks.values() for q in t if gaps.stage(_stage_difficulty(q["btl"])) == s) for s in ("easy", "medium", "hard")}}


if __name__ == "__main__":
    from app.db import SessionLocal
    path = sys.argv[2]
    with SessionLocal() as s:
        ver = s.get(CourseVersion, uuid.UUID(sys.argv[1]))
        out = load(s, ver, open(path, encoding="utf-8").read(), path.rsplit("/", 1)[-1], uuid.UUID(sys.argv[3]) if len(sys.argv) > 3 else None)
        if out["problems"]:
            print(json.dumps(out["problems"][:10], indent=1))
            sys.exit(1)
        s.commit()
        print(json.dumps(out, indent=1))
