"""AI reading of the course handout: one Gemini call reads every page and PROPOSES outcomes and levels, CO-PO links,
topic levels, prerequisite links and earlier (prerequisite) courses. Nothing changes until an admin applies the parts
they accept; even then links stay 'proposed' / POs unofficial until confirmed on their own screens."""
import re
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import curriculum, gateway, graph
from app.models import Course, CourseVersion, KnowledgeEdge, KnowledgeNode, ModelUsage, Outcome, OutcomeLink, SourceDocument, SourcePage

PARTS = ("outcomes", "topics", "prerequisites", "prerequisite_courses")
MAX_PAGES = 80
OUTLINE_KINDS = ("handout", "syllabus")


def pages(db: Session, v: CourseVersion) -> list[dict]:
    """Every extracted page of the handout and syllabus (all course files if there is neither), as citable spans."""
    docs = list(db.scalars(select(SourceDocument).where(SourceDocument.course_id == v.course_id, SourceDocument.status == "extracted")
                           .order_by(SourceDocument.created_at)))
    docs = [d for d in docs if d.kind in OUTLINE_KINDS] or docs
    out = []
    for d in docs:
        for pg in db.scalars(select(SourcePage).where(SourcePage.document_id == d.id).order_by(SourcePage.page_no)):
            out.append({"id": f"P{d.id.hex[:8]}-{pg.page_no}", "text": pg.corrected_text or pg.text, "source": d.filename, "page": pg.page_no})
    return out[:MAX_PAGES]


def _topics(db: Session, v: CourseVersion) -> list[KnowledgeNode]:
    return list(db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept")
                           .order_by(KnowledgeNode.external_id)))


def estimate(db: Session, v: CourseVersion) -> dict:
    ps = pages(db, v)
    chars = sum(len(p["text"][:20000]) for p in ps) + 200 * len(_topics(db, v)) + 3000
    return gateway.estimate(db, v.tenant_id, "intake", 1, input_tokens=chars // 4) | {"pages": len(ps)}


def read(db: Session, v: CourseVersion, user_id) -> dict:
    """Run the reading and keep the proposal on the version. Builds the rule-based outline first if there is none,
    so the model maps onto stable topic ids."""
    ps = pages(db, v)
    if not ps:
        raise ValueError("Upload the course handout first; no extracted pages were found.")
    course = db.get(Course, v.course_id)
    if not _topics(db, v):
        curriculum.outline_from_parse(db, v, curriculum.parse_outline([{"page_no": p["page"], "text": p["text"], "corrected_text": None,
                                                                         "tables": None} for p in ps]), course.code, course.title)
        db.flush()
    nodes = {n.external_id: n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id))}
    topics = [{"id": n.external_id, "name": n.name, "module": n.attrs.get("module"), "co": n.attrs.get("co"), "btl": n.attrs.get("btl")}
              for n in _topics(db, v)][:250]
    cos = [{"code": o.code, "text": o.text, "btl": o.target_btl}
           for o in db.scalars(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind == "CO").order_by(Outcome.code))]
    modules = [{"id": n.external_id, "name": n.name} for n in nodes.values() if n.kind == "module"]
    r = gateway.generate(db, tenant_id=v.tenant_id, template="intake", purpose="intake:read", course_id=v.course_id, spans=ps, user_id=user_id,
                         inputs={"course": {"code": course.code, "title": course.title}, "existing_topics": topics,
                                 "existing_outcomes": cos, "modules": modules})
    if r.data is None:
        raise ValueError(f"The reading could not be used: {'; '.join(r.issues)[:300]}")
    usage = db.get(ModelUsage, r.usage_id) if r.usage_id else None
    proposal = {**r.data, "issues": r.issues, "provider": r.provider, "model": r.model, "pages": len(ps),
                "cost_paise": str(usage.cost_paise) if usage else "0", "at": datetime.now(UTC).isoformat(), "applied": []}
    v.meta = {**(v.meta or {}), "ai_proposal": proposal}
    return proposal


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").upper()[:30] or "COURSE"


def apply(db: Session, v: CourseVersion, parts: list[str]) -> dict:
    """Write the accepted parts. Proposals only ever add or fill gaps: existing statements and approved links are kept."""
    prop = (v.meta or {}).get("ai_proposal")
    if not prop:
        raise ValueError("No AI reading to apply; run Read with AI first.")
    t, course = v.tenant_id, db.get(Course, v.course_id)
    nodes = {n.external_id: n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id))}
    by_name = {n.name.strip().lower(): k for k, n in nodes.items()}
    outs = {(o.kind, o.code): o for o in db.scalars(select(Outcome).where(Outcome.version_id == v.id))}
    done: dict[str, int] = {}
    note = f"AI reading ({prop.get('provider')}, {prop.get('at', '')[:10]})"

    def cite(x: dict) -> str:
        return f"{note}: {', '.join(x.get('citations') or [])}"[:500]

    def ref(x: str) -> str | None:
        return x if x in nodes else by_name.get(x.strip().lower())

    if "outcomes" in parts:
        n = 0
        for c in prop.get("outcomes", []):
            o = outs.get(("CO", c["code"]))
            if o is None:
                o = outs[("CO", c["code"])] = Outcome(tenant_id=t, version_id=v.id, kind="CO", code=c["code"], text=c["text"], source=cite(c))
                db.add(o)
            o.text = o.text or c["text"]
            o.target_btl = o.target_btl or c.get("btl")
            n += 1
        for po in prop.get("programme_outcomes", []):
            if (po["kind"], po["code"]) not in outs:  # unofficial until staff confirm against the institution's list
                outs[(po["kind"], po["code"])] = Outcome(tenant_id=t, version_id=v.id, kind=po["kind"], code=po["code"], text=po["text"],
                                                         official=False, source=cite(po))
                db.add(outs[(po["kind"], po["code"])])
                n += 1
        db.flush()
        have = {(x.co_code, x.po_code) for x in db.scalars(select(OutcomeLink).where(OutcomeLink.version_id == v.id))}
        for lk in prop.get("co_po", []):
            known_po = ("PO", lk["po"]) in outs or ("PSO", lk["po"]) in outs
            if ("CO", lk["co"]) in outs and known_po and (lk["co"], lk["po"]) not in have:
                db.add(OutcomeLink(tenant_id=t, version_id=v.id, co_code=lk["co"], po_code=lk["po"], strength=lk["strength"], approved=False))
                have.add((lk["co"], lk["po"]))
                n += 1
        done["outcomes"] = n

    if "topics" in parts:
        n, extra = 0, 0
        cos = {code for kind, code in outs if kind == "CO"} | {c["code"] for c in prop.get("outcomes", [])}
        for tp in prop.get("topics", []):
            key = ref(tp["id"]) if tp.get("id") else ref(tp["name"])
            if key is None:  # a topic the outline missed: add it under its module, or the course
                mod = str(tp.get("module") or "")
                parent = mod if mod in nodes else f"M{mod}" if f"M{mod}" in nodes else course.code
                extra += 1
                key = f"AI.{extra}"
                while key in nodes:
                    extra += 1
                    key = f"AI.{extra}"
                nodes[key] = KnowledgeNode(tenant_id=t, version_id=v.id, external_id=key, kind="concept", name=tp["name"][:300],
                                           parent_external_id=parent, position=900 + extra, attrs={"ai_proposed": True, "pending": []})
                db.add(nodes[key])
                by_name[tp["name"].strip().lower()] = key
                db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=parent, target_id=key, type="contains"))
            node = nodes[key]
            attrs = dict(node.attrs or {})
            if tp.get("co") in cos and not attrs.get("co"):
                attrs["co"] = tp["co"]
            if tp.get("btl") and not attrs.get("btl"):
                attrs["btl"] = tp["btl"]
            attrs["pending"] = [f for f in attrs.get("pending", []) if f not in attrs]
            node.attrs = attrs
            if attrs.get("co") or attrs.get("btl"):
                curriculum._upsert_mapping(db, v, "concept", key, knowledge_id=key, co_code=attrs.get("co"), btl=attrs.get("btl"), source=cite(tp))
            n += 1
        done["topics"] = n

    db.flush()
    edges = list(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.type == "requires")))
    pairs = [(e.source_id, e.target_id) for e in edges]

    def link(a: str, b: str, why: str) -> bool:
        if a == b or (a, b) in pairs or graph.find_cycle([*pairs, (a, b)]):
            return False
        pairs.append((a, b))
        db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=a, target_id=b, type="requires", status="proposed", evidence=why[:500]))
        return True

    if "prerequisites" in parts:
        done["prerequisites"] = sum(link(a, b, f"{note}: {x['reason']}") for x in prop.get("prerequisites", [])
                                    if (a := ref(x["before"])) and (b := ref(x["after"])))

    if "prerequisite_courses" in parts:
        n = 0
        for i, pc in enumerate(prop.get("prerequisite_courses", []), 1):
            cid = f"PC-{_slug(pc.get('code') or pc['name'])}"
            if cid not in nodes:
                nodes[cid] = KnowledgeNode(tenant_id=t, version_id=v.id, external_id=cid, kind="cluster", name=pc["name"][:300],
                                           parent_external_id=course.code, position=i, attrs={"role": "subject prerequisite",
                                                                                              "code": pc.get("code"), "source": cite(pc)})
                db.add(nodes[cid])
                db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=course.code, target_id=cid, type="contains"))
            for j, name in enumerate(pc.get("concepts", []), 1):
                fid = f"{cid}.{j}"
                if fid not in nodes:  # foundation topics get their own material and are linked to the topics that need them
                    nodes[fid] = KnowledgeNode(tenant_id=t, version_id=v.id, external_id=fid, kind="foundation", name=name[:300],
                                               parent_external_id=cid, position=j, attrs={"btl": 2, "prerequisite_course": pc["name"]})
                    db.add(nodes[fid])
                    db.add(KnowledgeEdge(tenant_id=t, version_id=v.id, source_id=cid, target_id=fid, type="contains"))
                    n += 1
                for need in pc.get("needed_by", []):
                    if (b := ref(need)) and nodes[b].kind == "concept":
                        link(fid, b, f"{note}: from {pc['name']} — {pc['reason']}")
        done["prerequisite_courses"] = n
    prop["applied"] = sorted(set(prop.get("applied", [])) | set(parts))
    v.meta = {**v.meta, "ai_proposal": prop}
    db.flush()
    return done


def spend(db: Session, course_id) -> dict:
    """The meter after the fact: what AI has cost this course so far, by action."""
    rows = db.execute(select(ModelUsage.template, func.count(), func.coalesce(func.sum(ModelUsage.cost_paise), 0),
                             func.coalesce(func.sum(ModelUsage.input_tokens + ModelUsage.output_tokens), 0))
                      .where(ModelUsage.course_id == course_id).group_by(ModelUsage.template))
    by = [{"template": tpl, "calls": c, "cost_paise": str(p), "tokens": int(tok)} for tpl, c, p, tok in rows]
    return {"total_paise": str(sum((Decimal(b["cost_paise"]) for b in by), Decimal(0))),
            "calls": sum(b["calls"] for b in by), "by": sorted(by, key=lambda b: b["template"])}
