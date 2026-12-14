"""Course structure: import, deterministic outline parser, version clone and diff."""
import re
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Asset, AssetVersion, Blueprint, CourseVersion, Item, KnowledgeEdge, KnowledgeNode, Mapping, Outcome, OutcomeLink, Rubric

LEVELS = {"programme": 0, "course": 1, "cluster": 2, "foundation": 3, "module": 2, "week": 3, "topic": 4, "concept": 5,
          "competency": 6}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def import_course_json(db: Session, v: CourseVersion, spec: dict) -> dict:
    """Load the supplied proposed mapping (course.json shape). Everything stays 'proposed' with pending fields."""
    db.execute(delete(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id))
    db.execute(delete(KnowledgeNode).where(KnowledgeNode.version_id == v.id))
    t, code = v.tenant_id, spec["code"]
    nodes, edges = [], []

    def node(ext, kind, name, parent=None, pos=0, **attrs):
        nodes.append(KnowledgeNode(tenant_id=t, version_id=v.id, external_id=ext, kind=kind, name=name,
                                   parent_external_id=parent, position=pos, attrs=attrs))
        if parent:
            edges.append((parent, ext, "contains"))

    node(code, "course", spec["title"], None, 0, source=spec.get("source"), status_note=spec.get("status"))
    groups = []
    for n in spec["nodes"]:
        if n.get("group") and n["group"] not in groups:
            groups.append(n["group"])
    for i, g in enumerate(groups):
        node(f"FG-{slug(g)}", "cluster", g, code, i, role="subject prerequisite")
    for i, name in enumerate(spec["modules"], 1):
        node(f"M{i}", "module", name, code, 100 + i)
    weeks = sorted({n["week"] for n in spec["nodes"] if n.get("week")})
    for w in weeks:
        mod = next(n["module"] for n in spec["nodes"] if n.get("week") == w)
        node(f"WK{w}", "week", f"Week {w}", f"M{mod}", w)
    for i, n in enumerate(spec["nodes"]):
        if n.get("group"):
            node(n["id"], "foundation", n["name"], f"FG-{slug(n['group'])}", i,
                 pending=["competency", "expected_output", "hours", "source_page"])
        else:
            node(n["id"], "concept", n["name"], f"WK{n['week']}", i, week=n["week"], module=n["module"], co=n.get("co"),
                 btl=n.get("btl"), pending=["competency", "expected_output", "hours", "source_page", "po_mapping"],
                 inferred=["co", "btl"])
        for r in n.get("req", []):
            edges.append((r, n["id"], "requires"))
    db.add_all(nodes)
    for s, tgt, typ in edges:
        db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=s, target_id=tgt, type=typ,
                             evidence="proposed mapping (course.json)" if typ == "requires" else ""))
    cos = sorted({n["co"] for n in spec["nodes"] if n.get("co")})
    for co in cos:
        if not db.scalar(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind == "CO", Outcome.code == co)):
            btl = max(n["btl"] for n in spec["nodes"] if n.get("co") == co)
            db.add(Outcome(tenant_id=t, version_id=v.id, kind="CO", code=co, text="", target_btl=btl,
                           source="proposed mapping; statement pending faculty review"))
    for n in spec["nodes"]:
        if n.get("co"):
            _upsert_mapping(db, v, "concept", n["id"], knowledge_id=n["id"], co_code=n["co"], btl=n["btl"],
                            source="proposed mapping (course.json)")
    db.flush()
    return {"nodes": len(nodes), "edges": len(edges), "cos": len(cos)}


def _upsert_mapping(db: Session, v: CourseVersion, target_type: str, ref: str, **vals) -> Mapping:
    m = db.scalar(select(Mapping).where(Mapping.version_id == v.id, Mapping.target_type == target_type,
                                        Mapping.target_ref == ref))
    if m is None:
        m = Mapping(tenant_id=v.tenant_id, version_id=v.id, target_type=target_type, target_ref=ref)
        db.add(m)
    for k, val in vals.items():
        setattr(m, k, val)
    return m


ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12}
NORM = str.maketrans({"–": "-", "—": "-", " ": " ", "•": "•"})
MODULE_RE = re.compile(r"^\s*(?:module|unit)\s*[^\w\s]{0,2}\s*(\d+|[ivx]{1,4})\b\s*[^\w\s]*\s*(.*)$", re.I)
WEEK_RE = re.compile(r"^\s*(?:week|wk)\s*[^\w\s]{0,2}\s*(\d+)\b\s*[^\w\s]*\s*(.*)$", re.I)
SESSION_RE = re.compile(r"^\s*(?:session|lecture|class|practical)\s*[-:.]?\s*(\d+)\s*[-:.)]*\s*(.+)$", re.I)
CO_RE = re.compile(r"^\s*(CO\s*-?\s*\d+)\b\s*[-:.)]?\s*(.+)$", re.I)
BULLET_RE = re.compile(r"^\s*(?:[-*•▪]|\d+\.\d+|\(?[a-z]\))\s*(.+)$")
STOP_RE = re.compile(r"^\s*(text ?books?|reference books?|references|suggested readings?|reading list|assessment|evaluation|"
                     r"course outcomes?|lab experiments?|list of experiments|co-?po|mapping of|session plan|lesson plan|course plan|"
                     r"schedule|prerequisites?)\b", re.I)
BTL_RE = re.compile(r"\b(?:BTL|K|L)\s*-?\s*([1-6])\b", re.I)
VERBS = {"remember": 1, "understand": 2, "apply": 3, "analyse": 4, "analyze": 4, "evaluate": 5, "create": 6}
MOD_REF = re.compile(r"^\s*M(\d+)\s*[:·-]\s*", re.I)
KEY_PREFIX = re.compile(r"^\s*(?:w|week|wk|unit|module|session|lecture|s\.?\s?no\.?)\s*[-:.]?\s*", re.I)


def _num(s: str) -> int | None:
    s = KEY_PREFIX.sub("", s or "").strip().rstrip(".").lower()
    return int(s) if s.isdigit() else ROMAN.get(s)


SMALL = {"of", "and", "for", "the", "in", "to", "with", "on", "a", "an", "or", "by", "at"}


def _title(t: str) -> str:
    """'FOUNDATIONS OF SQL FOR HR' -> 'Foundations of SQL for HR' (short all-caps words are kept as acronyms)."""
    t = t.strip(" ·:-.|")
    if not (t.isupper() and len(t) > 3):
        return t
    words = [w.lower() if w.lower() in SMALL else w if len(w) <= 3 else w.capitalize() for w in t.split()]
    return " ".join(words)[:1].upper() + " ".join(words)[1:]


def _btl(text: str) -> int | None:
    if re.fullmatch(r"\s*[1-6]\s*", text or ""):
        return int(text)
    if m := BTL_RE.search(text or ""):
        return int(m[1])
    return next((v for k, v in VERBS.items() if re.search(rf"\b{k}\b", text or "", re.I)), None)


def split_topics(text: str) -> list[str]:
    """'a · b · c' or 'a; b' or 'a, b, c.' (commas inside brackets are kept)."""
    text = MOD_REF.sub("", text).strip().rstrip(".")
    sep = r"\s*[·;•]\s*" if re.search(r"[·;•]", text) else r",\s*(?![^()]*\))|\.\s+"
    parts = [p.strip(" .-") for p in re.split(sep, text)]
    return [p[0].upper() + p[1:] for p in parts if len(p) > 1]


def _weeks(text: str) -> list[int]:
    out = []
    for m in re.finditer(r"W\s*(\d+)\s*(?:-\s*W?\s*(\d+))?", text or "", re.I):
        lo, hi = int(m[1]), int(m[2] or m[1])
        out += list(range(lo, min(hi, lo + 30) + 1))
    return out


def _col(header: list[str], pat: str, skip: int | None = None) -> int | None:
    return next((i for i, h in enumerate(header) if i != skip and re.search(pat, h, re.I)), None)


def parse_outline(pages: list[dict]) -> dict:
    """Deterministic parse of extracted pages into modules → weeks → topics plus course outcomes, with page refs.
    Tables come first (week/session/unit topic tables, CO tables with Bloom level and week mapping); text headings
    (Module/Unit with numbers or roman numerals, Week, Session, CO-1, bullets, comma lists under a unit) fill in what
    tables do not give. Lines that fit no pattern are 'ambiguous' and left for staff."""
    modules: dict[int, dict] = {}
    outcomes, ambiguous = [], []

    def mod(n: int, src: dict, title: str = "", inferred: bool = False) -> dict:
        m = modules.setdefault(n, {"number": n, "title": "", "weeks": [], "topics": [], "source": src, "inferred": inferred})
        if title and not m["title"]:
            m["title"] = title
        return m

    def week(m: dict, n: int, src: dict, title: str = "") -> dict:
        for mm in modules.values():
            if w := next((w for w in mm["weeks"] if w["number"] == n), None):
                return w
        w = {"number": n, "title": title, "topics": [], "source": src}
        m["weeks"].append(w)
        return w

    def topic(container: dict, name: str, src: dict, **attrs) -> None:
        name = name.strip()[:300]
        if len(name) > 1 and name.lower() not in {t["name"].lower() for t in container["topics"]}:
            container["topics"].append({"name": name, "source": src, **{k: v for k, v in attrs.items() if v}})

    # 1 tables
    co_table = topic_table = False
    week_mod: dict[int, int] = {}
    for pg in pages:
        if pg.get("corrected_text"):
            continue  # staff corrected the text; its tables may be stale
        for rows in pg.get("tables") or []:
            headless = bool(re.match(r"^\s*CO\s*-?\s*\d", rows[0][0], re.I))  # CO rows with no header row
            hdr = ["CO", "Statement"] if headless else [h.translate(NORM) for h in rows[0]]
            width = max(len(hdr), *(len(r) for r in rows))
            body = [[c.translate(NORM) for c in r] + [""] * (width - len(r)) for r in (rows if headless else rows[1:])]
            src = {"page": pg["page_no"], "excerpt": " | ".join(hdr)[:160]}
            if not co_table and body and (re.match(r"^\s*co\b|course outcome", hdr[0], re.I)
                                          and sum(bool(re.match(r"^\s*CO\s*-?\s*\d", r[0], re.I)) for r in body) >= len(body) / 2):
                co_table = True
                st = _col(hdr, r"statement|outcome|description", skip=0) or 1
                bl, mp = _col(hdr, r"btl|bloom|level"), _col(hdr, r"module|week|unit|mapping", skip=0)
                for r in body:
                    if m := re.match(r"^\s*CO\s*-?\s*(\d+)", r[0], re.I):
                        ref = r[mp] if mp is not None else ""
                        mm = re.search(r"\bM\s*(\d+)", ref)
                        for w in _weeks(ref):
                            week_mod.setdefault(w, int(mm[1]) if mm else 0)
                        outcomes.append({"code": f"CO{m[1]}", "text": r[st].strip(), "btl": _btl(r[bl] if bl is not None else " ".join(r[1:])),
                                         "weeks": _weeks(ref), "source": {"page": pg["page_no"], "excerpt": " | ".join(r)[:160]}})
                continue
            tc = _col(hdr, r"topic|syllabus|content|title|description", skip=0)
            first = hdr[0].lower()
            if topic_table or tc is None or not re.match(r"(week|wk|unit|module|session|lecture|s\.?\s?no|sl|#|\d)", first):
                continue
            topic_table = True
            by = "week" if re.match(r"week|wk", first) else "unit" if re.match(r"unit|module", first) else "session"
            co_c = _col(hdr, r"^\s*co\b|course outcome", skip=tc)
            btl_c, hr_c = _col(hdr, r"btl|bloom|level"), _col(hdr, r"hour|hrs|periods|duration")
            unit_c = _col(hdr, r"^\s*(unit|module)\b", skip=0) if by != "unit" else None
            wk_c = _col(hdr, r"^\s*(week|wk)\b", skip=0) if by == "session" else None
            for r in body:
                n = _num(r[0])
                if n is None or not r[tc].strip():
                    continue
                rsrc = {"page": pg["page_no"], "excerpt": " | ".join(c for c in r if c)[:160]}
                extra = {"co": (re.sub(r"\s+|-", "", r[co_c]).upper() or None) if co_c is not None else None,
                         "btl": _btl(r[btl_c]) if btl_c is not None else None,
                         "hours": float(h[0]) if hr_c is not None and (h := re.findall(r"\d+(?:\.\d+)?", r[hr_c])) else None}
                mref = MOD_REF.match(r[tc])
                mnum = int(mref[1]) if mref else (_num(r[unit_c]) if unit_c is not None else None)
                if by == "unit":
                    m = mod(n, rsrc)
                    for t in split_topics(r[tc]):
                        topic(m, t, rsrc, **extra)
                elif by == "week" or (wk_c is not None and _num(r[wk_c])):
                    wn = n if by == "week" else _num(r[wk_c])
                    m = mod(mnum or week_mod.get(wn) or 1, rsrc, inferred=not (mnum or week_mod.get(wn)))
                    w = week(m, wn, rsrc)
                    for t in (split_topics(r[tc]) if by == "week" else [MOD_REF.sub("", r[tc])]):
                        topic(w, t, rsrc, **extra)
                else:  # numbered sessions: one topic per row, grouped by unit when the table says so
                    m = mod(mnum or 1, rsrc, inferred=not mnum)
                    topic(m, MOD_REF.sub("", r[tc]), rsrc, **extra)

    # 2 text: module titles, outcomes (when no CO table) and topics (when no topic table)
    cur = wk = co_open = None
    prose: list[str] = []
    collecting = None

    def flush():
        nonlocal prose
        if cur is not None and prose:
            for t in split_topics(" ".join(prose)):
                if len(t) <= 120:
                    topic(cur, t, psrc)
                else:
                    ambiguous.append({"page": psrc["page"], "excerpt": t[:160]})
        prose = []

    psrc = {}
    for pg in pages:
        for raw in (pg.get("corrected_text") or pg["text"]).splitlines():
            line = raw.translate(NORM).strip()
            if not line:
                continue
            src = {"page": pg["page_no"], "excerpt": line[:160]}
            if (m := MODULE_RE.match(line)) and (n := _num(m[1])):
                flush()
                cur, wk, co_open, collecting = mod(n, src, _title(m[2])), None, None, "unit"
                continue
            if STOP_RE.match(line) and len(line) < 60:
                flush()
                wk, co_open, collecting = None, None, None
                if not re.match(r"\s*course outcomes?", line, re.I):
                    continue
            if not co_table and (m := CO_RE.match(line)):
                flush()
                txt = m[2].strip()
                co_open = {"code": re.sub(r"[\s-]+", "", m[1]).upper(), "text": txt, "btl": _btl(txt), "weeks": [], "source": src}
                outcomes.append(co_open)
                continue
            if co_open and not co_open["text"].rstrip().endswith(".") and len(line) < 140 and not BULLET_RE.match(line):
                co_open["text"] += " " + line
                co_open["btl"] = co_open["btl"] or _btl(line)
                continue
            co_open = None
            if topic_table:
                continue
            if m := WEEK_RE.match(line):
                flush()
                if cur is None:
                    cur = mod(1, src, "Module 1", inferred=True)
                wk, collecting = week(cur, int(m[1]), src, m[2].strip()), "week"
                for t in re.split(r"[;,]", m[2]):
                    topic(wk, t, src)
                continue
            if m := SESSION_RE.match(line):
                topic(wk or cur or mod(1, src, "Module 1", inferred=True), m[2], src)
                continue
            if (wk or (collecting == "unit" and cur)) and (m := BULLET_RE.match(line)):
                topic(wk or cur, m[1], src)
                continue
            if collecting == "unit" and cur and not wk and len(line) <= 300 and len(prose) < 12:
                psrc = psrc if prose else src
                prose.append(line)
            elif wk is not None and len(line) > 40:
                ambiguous.append(src)
    flush()
    for o in outcomes:  # tidy statements: drop the trailing Bloom/mapping columns captured from flattened text
        o["text"] = re.sub(r"\s*\b(?:BTL|K|L)\s*-?\s*[1-6]\b.*$", "", o["text"]).strip() or o["text"]
    codes = [o["code"] for o in outcomes]
    conflicts = sorted({c for c in codes if codes.count(c) > 1 and len({o["text"] for o in outcomes if o["code"] == c}) > 1})
    seen, uniq = set(), []
    for o in outcomes:
        if o["code"] not in seen:
            seen.add(o["code"])
            uniq.append(o)
    mods = []
    for n in sorted(modules):
        m = modules[n]
        m["title"] = m["title"] or f"Module {n}"
        m["weeks"].sort(key=lambda w: w["number"])
        if m["weeks"] or m["topics"] or not m.get("inferred"):
            mods.append(m)
    return {"modules": mods, "outcomes": uniq, "ambiguous": ambiguous, "conflicts": conflicts}


def outline_from_parse(db: Session, v: CourseVersion, parsed: dict, course_code: str, course_title: str) -> dict:
    """Write a parsed outline as proposed nodes. Topics become concepts; fields the source did not give stay pending.
    A re-parse replaces the outline, so concept mappings of the old outline go with it."""
    db.execute(delete(Mapping).where(Mapping.version_id == v.id, Mapping.target_type == "concept"))
    db.execute(delete(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id))
    db.execute(delete(KnowledgeNode).where(KnowledgeNode.version_id == v.id))
    t = v.tenant_id
    db.add(KnowledgeNode(tenant_id=t, version_id=v.id, external_id=course_code, kind="course", name=course_title))
    week_co = {w: o["code"] for o in parsed["outcomes"] for w in o.get("weeks", [])}
    co_btl = {o["code"]: o.get("btl") for o in parsed["outcomes"]}
    count = 0

    def concept(cid, parent, pos, tp, week, module):
        co = tp.get("co") or week_co.get(week)
        btl = tp.get("btl") or co_btl.get(co)
        attrs = {"week": week, "module": module, "sources": [tp["source"]], "co": co, "btl": btl, "hours": tp.get("hours")}
        attrs = {k: val for k, val in attrs.items() if val is not None}
        attrs["pending"] = [f for f, key in (("co", "co"), ("btl", "btl"), ("competency", None), ("expected_output", None), ("hours", "hours"))
                            if key is None or key not in attrs]
        db.add(KnowledgeNode(tenant_id=t, version_id=v.id, external_id=cid, kind="concept", name=tp["name"][:300],
                             parent_external_id=parent, position=pos, attrs=attrs))
        db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=parent, target_id=cid, type="contains"))
        if co or btl:  # proposed concept→CO mapping from the document; staff confirm it on the outcomes page
            _upsert_mapping(db, v, "concept", cid, knowledge_id=cid, co_code=co, btl=btl, source="parsed from the course document")

    for m in parsed["modules"]:
        mid = f"M{m['number']}"
        db.add(KnowledgeNode(tenant_id=t, version_id=v.id, external_id=mid, kind="module", name=m["title"],
                             parent_external_id=course_code, position=m["number"],
                             attrs={"sources": [m["source"]], "inferred": ["structure"] if m.get("inferred") else []}))
        db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=course_code, target_id=mid, type="contains"))
        for i, tp in enumerate(m.get("topics", []), 1):
            concept(f"U{m['number']}.{i}", mid, i, tp, None, m["number"])
            count += 1
        for w in m["weeks"]:
            wid = f"WK{w['number']}"
            db.add(KnowledgeNode(tenant_id=t, version_id=v.id, external_id=wid, kind="week", name=f"Week {w['number']}",
                                 parent_external_id=mid, position=w["number"], attrs={"sources": [w["source"]]}))
            db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=mid, target_id=wid, type="contains"))
            for i, tp in enumerate(w["topics"], 1):
                concept(f"W{w['number']}.{i}", wid, i, tp, w["number"], m["number"])
                count += 1
    for o in parsed["outcomes"]:
        if not db.scalar(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind == "CO", Outcome.code == o["code"])):
            db.add(Outcome(tenant_id=t, version_id=v.id, kind="CO", code=o["code"], text=o["text"], target_btl=o.get("btl"),
                           source=f"page {o['source']['page']}: {o['source']['excerpt']}"))
    db.flush()
    return {"concepts": count, "modules": len(parsed["modules"]), "weeks": sum(len(m["weeks"]) for m in parsed["modules"]),
            "outcomes": len(parsed["outcomes"]), "ambiguous": len(parsed["ambiguous"]), "conflicts": parsed["conflicts"]}


def clone_version(db: Session, v: CourseVersion, user_id=None) -> CourseVersion:
    """New draft copying nodes, edges, outcomes, approved CO-PO links, mappings, material and the question bank."""
    last = db.scalar(select(CourseVersion.number).where(CourseVersion.course_id == v.course_id)
                     .order_by(CourseVersion.number.desc()).limit(1))
    nv = CourseVersion(tenant_id=v.tenant_id, course_id=v.course_id, number=last + 1, status="draft",
                       label=f"Draft {last + 1}", is_demo=v.is_demo, based_on_id=v.id, meta=dict(v.meta or {}))
    db.add(nv)
    db.flush()
    history = []
    for model in (KnowledgeNode, KnowledgeEdge, Outcome, OutcomeLink, Mapping, Asset, Item, Rubric, Blueprint):
        for row in db.scalars(select(model).where(model.version_id == v.id)):
            if model is OutcomeLink and not row.approved:
                continue
            data = {c.name: getattr(row, c.name) for c in model.__table__.columns if c.name not in ("id", "created_at")}
            data["version_id"] = nv.id
            new = model(id=uuid.uuid4(), **data)
            db.add(new)
            if model is Asset:  # history restarts in the new draft from the released content
                new.current_no = 1
                history.append(AssetVersion(tenant_id=v.tenant_id, asset_id=new.id, number=1, content=row.content, note=f"from version {v.number}"))
    db.flush()
    db.add_all(history)
    db.flush()
    return nv


def nodes_edges(db: Session, version_id) -> tuple[list[KnowledgeNode], list[KnowledgeEdge]]:
    nodes = list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == version_id)
                            .order_by(KnowledgeNode.position, KnowledgeNode.external_id)))
    edges = list(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == version_id)))
    return nodes, edges


def node_dict(n: KnowledgeNode) -> dict:
    return {"id": n.external_id, "kind": n.kind, "name": n.name, "name_te": n.name_te, "parent": n.parent_external_id,
            "position": n.position, "attrs": n.attrs}


def edge_dict(e: KnowledgeEdge) -> dict:
    return {"source_id": e.source_id, "target_id": e.target_id, "type": e.type, "min_btl": e.min_btl,
            "evidence": e.evidence, "status": e.status}


def diff(a: list[KnowledgeNode], b: list[KnowledgeNode]) -> dict:
    da, dbb = {n.external_id: n for n in a}, {n.external_id: n for n in b}
    changed = [k for k in da.keys() & dbb.keys()
               if (da[k].name, da[k].parent_external_id, da[k].attrs) != (dbb[k].name, dbb[k].parent_external_id, dbb[k].attrs)]
    return {"added": sorted(dbb.keys() - da.keys()), "removed": sorted(da.keys() - dbb.keys()), "changed": sorted(changed)}
