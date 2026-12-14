"""Generation control: build DAG per node = draft lesson -> dependent slides -> automated checks.
Human approval and release happen in the review queue (step 14), never inside a job."""
import re
import uuid
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import assets, gateway, jobs
from app.config import settings
from app.models import (Asset, Build, BudgetReservation, Course, CourseVersion, Job, KnowledgeNode, ModelUsage, SourceDocument,
                        SourcePage)
from app.prompts import SYSTEM_RULES_VERSION, TEMPLATES

FORMATS = ("lesson", "slides")
EST_TOKENS = {"write": (3000, 6000), "slides": (4000, 6000)}  # (input, output) planning estimates per node


STOP = {"and", "the", "for", "with", "from", "into", "what", "when", "how", "why", "use", "using", "data", "vs", "its", "their", "your"}
# Teaching material first; outlines (handout, syllabus) only when nothing else mentions the concept.
KIND_RANK = {"notes": 0, "slm": 0, "book": 1, "pptx": 1, "lab": 2, "other": 2, "past_paper": 3, "rubric": 3, "handout": 4, "syllabus": 5}


def spans_for(db: Session, v: CourseVersion, node: KnowledgeNode, limit: int = 3, window: int = 1500) -> list[dict]:
    """Approved source passages for a concept: reviewed, extracted, rights-cleared pages ranked by teaching material
    over outlines, then exact-name match, then keyword hits. Each span is a window around the match, not a whole page."""
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", node.name) if w.lower() not in STOP][:6] or [node.name.lower()]
    text = func.coalesce(SourcePage.corrected_text, SourcePage.text)
    q = (select(SourcePage, SourceDocument.kind, SourceDocument.filename).join(SourceDocument, SourceDocument.id == SourcePage.document_id)
         .where(SourceDocument.course_id == v.course_id, SourceDocument.status == "extracted",
                SourceDocument.rights.in_(("owned", "licensed", "open")), or_(*[text.ilike(f"%{w}%") for w in words])))
    name, need = node.name.lower(), max(1, (len(words) + 1) // 2)
    scored = []
    for pg, kind, filename in db.execute(q.limit(500)):
        body = pg.corrected_text or pg.text
        low = body.lower()
        hits = sum(w in low for w in words)
        if hits >= need:  # more mentions of the topic and running prose (not an outline table) rank higher
            rank = KIND_RANK.get(kind, 2)
            scored.append(((rank >= 4, name not in low, -low.count(name), bool(pg.tables), -hits, rank, pg.page_no), pg, kind, filename, body, low))
    scored.sort(key=lambda x: x[0])
    if any(not s[0][0] for s in scored):
        scored = [s for s in scored if not s[0][0]]
    out = []
    for _, pg, kind, filename, body, low in scored[:limit]:
        at = low.find(name)
        at = at if at >= 0 else min(low.find(w) for w in words if w in low)
        start = max(0, at - window // 3)
        out.append({"id": f"P{pg.document_id.hex[:8]}-{pg.page_no}", "text": body[start:start + window], "source": filename,
                    "page": pg.page_no, "kind": kind})
    return out


LESSON_FIELDS = {"what": "what", "why": "why", "use": "where_used", "prior_skill": "prerequisites", "target": "target",
                 "analogy": "analogy", "example": "worked_example", "common_error": "failure_mode", "transfer": "independent_application",
                 "worked_key": "solution", "recap": "recap"}
LIST_FIELDS = {"where_used", "prerequisites", "recap"}


def _lines(t: str) -> list[str]:
    return [x.strip(" -•*") for x in re.split(r"\n|(?<=[.!?])\s+(?=[A-Z])", t or "") if x.strip(" -•*")]


def _refs(spans: list[dict], cited: set[str] | None = None) -> list[dict]:
    return [{"source": s.get("source", s["id"]), "page": s.get("page"), "note": s["id"]} for s in spans if cited is None or s["id"] in cited]


def lesson_from_draft(node: KnowledgeNode, sections: list[dict], spans: list[dict]) -> dict:
    """A model draft (named sections) in the shape learners and the lesson editor use. Citations become source refs."""
    out, cited, illustrative = {"title": node.name}, set(), False
    for sec in sections:
        field, text = LESSON_FIELDS.get(sec.get("name")), (sec.get("text") or "").strip()
        if not field or not text:
            continue
        cited |= set(sec.get("citations") or [])
        illustrative |= bool(sec.get("illustrative"))
        out[field] = _lines(text) if field in LIST_FIELDS else {"steps": [{"say": x} for x in _lines(text)]} if field == "worked_example" else text
    return out | {"illustrative": illustrative, "source_refs": _refs(spans, cited) or _refs(spans)}


def lesson_skeleton(node: KnowledgeNode, spans: list[dict], reason: str) -> dict:
    """AI off: an empty lesson for faculty to write, with the source passages that mention the concept beside it."""
    return {"title": node.name, "skeleton": True, "reason": reason, "what": "", "why": "", "target": "", "recap": [],
            "source_refs": _refs(spans), "source_excerpts": [{"id": s["id"], "source": s.get("source"), "page": s.get("page"),
                                                              "text": s["text"][:900]} for s in spans]}


def estimate(db: Session, v: CourseVersion, node_ids: list[str], formats: list[str]) -> dict:
    n = len(node_ids)
    templates = [t for f, t in (("lesson", "write"), ("slides", "slides")) if f in formats]
    tokens = {"input": sum(EST_TOKENS[t][0] for t in templates) * n, "output": sum(EST_TOKENS[t][1] for t in templates) * n}
    out = {"nodes": n, "formats": formats, "jobs": n * (len(templates) + 1), "tokens": tokens, "ai_mode": settings.ai_mode,
           "cost_paise": None, "notes": []}
    if settings.ai_mode == "live" and settings.gemini_model:
        p = gateway.prices(db, v.tenant_id, "gemini", settings.gemini_model)
        if "input_token" in p and "output_token" in p:
            out["cost_paise"] = str(gateway.cost(p, tokens))
        else:
            out["notes"].append("No dated price configured: live generation will be refused.")
    elif settings.ai_mode == "off":
        out["cost_paise"] = "0"
        out["notes"].append("AI is off: jobs create authoring skeletons for faculty; no model calls, no cost.")
    else:
        out["cost_paise"] = "0"
        out["notes"].append("Fixture mode: deterministic local drafts, zero network, zero cost. Not real generation.")
    return out


def create(db: Session, v: CourseVersion, options: dict, user_id) -> Build:
    b = Build(tenant_id=v.tenant_id, version_id=v.id, status="running", options=options, created_by=user_id,
              estimate=estimate(db, v, options["node_ids"], options["formats"]))
    db.add(b)
    db.flush()
    for nid in options["node_ids"]:
        base = {"build_id": str(b.id), "node": nid, "language": options["language"], "level": options["depth"]}
        deps = []
        if "lesson" in options["formats"]:
            deps.append(jobs.enqueue(db, v.tenant_id, "draft_asset", {**base, "template": "write"}, build_id=b.id, user_id=user_id).id)
        if "slides" in options["formats"]:
            deps.append(jobs.enqueue(db, v.tenant_id, "draft_asset", {**base, "template": "slides"}, build_id=b.id,
                                     depends_on=deps[:1], user_id=user_id).id)
        jobs.enqueue(db, v.tenant_id, "check_assets", base, build_id=b.id, depends_on=deps, user_id=user_id)
    return b


def _key(template: str, p: dict) -> str:
    kind = "lesson" if template == "write" else "deck"
    return f"{kind}:{p['node']}:{p['level']}:{p['language']}"


@jobs.handler("draft_asset")
def draft_asset(db: Session, job: Job) -> dict:
    p = job.payload
    b = db.get(Build, uuid.UUID(p["build_id"]))
    v = db.get(CourseVersion, b.version_id)
    node = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.external_id == p["node"]))
    if node is None:
        raise ValueError(f"node {p['node']} not in version")
    template = p["template"]
    key = _key(template, p)
    if template == "slides":
        lesson = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == _key("write", p)))
        spans = [{"id": lesson.key, "text": str(lesson.content)[:6000]}] if lesson else []
    else:
        spans = spans_for(db, v, node)
    model = settings.gemini_model if settings.ai_mode == "live" else settings.ai_mode
    fp = assets.fingerprint(source_hash=assets.digest(spans), node=node.external_id, language=p["language"], level=p["level"],
                            template=template, template_version=TEMPLATES[template]["version"], rules_version=SYSTEM_RULES_VERSION,
                            model=model or "", schema_version=TEMPLATES[template]["version"])
    existing = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == key))
    if existing and existing.fingerprint == fp and existing.status != "stale":
        return {"asset": key, "reused": True, "billed": False}
    course = db.get(Course, v.course_id)
    try:
        r = gateway.generate(db, tenant_id=v.tenant_id, template=template, purpose=f"build:{template}", course_id=course.id,
                             job_id=job.id, idempotency_key=f"job:{job.id}:{fp}", spans=spans,
                             inputs={"node": node.external_id, "node_name": node.name, "level": p["level"], "language": p["language"]})
        status, origin = ("draft" if r.status == "ok" else "needs_review"), ("fixture" if r.provider == "fixture" else "ai")
        if template == "write" and r.data:
            content = lesson_from_draft(node, r.data.get("sections") or [], spans) | {"issues": r.issues}
        elif r.data:
            content = {"draft": r.data, "issues": r.issues, "slides": _save_slides(db, v, node, p, r.data.get("slides") or [], status, origin, fp)}
        else:
            content = {"issues": r.issues}
    except gateway.AiUnavailable as e:
        content = (lesson_skeleton(node, spans, str(e)) if template == "write"
                   else {"skeleton": True, "reason": str(e), "outline": ["objectives", "worked_calculation", "practice", "recap"]})
        status, origin = "needs_review", "template"
    a, _ = assets.save(db, v, key, node_id=node.external_id, kind="lesson" if template == "write" else "slide_deck",
                       content=content, level=p["level"], language=p["language"], origin=origin, status=status, fp=fp,
                       depends_on=[_key("write", p)] if template == "slides" else [], source_refs=[s["id"] for s in spans],
                       note=f"build {b.id}")
    return {"asset": key, "status": status, "origin": origin, "reused": False}


def _save_slides(db: Session, v: CourseVersion, node: KnowledgeNode, p: dict, slides: list[dict], status: str, origin: str, fp: str) -> list[str]:
    """Each drafted slide becomes a learner-facing slide asset (same keys as curated decks), pending review."""
    keys = []
    for n, sl in enumerate(slides, 1):
        k = f"slide:{node.external_id}:{p['language']}:{n:02d}"
        assets.save(db, v, k, node_id=node.external_id, kind="slide", content={**sl, "n": n, "deck": f"{node.external_id}:{p['language']}"},
                    language=p["language"], origin=origin, status=status, fp=fp, depends_on=[_key("write", p)],
                    source_refs=[_key("write", p)], note="drafted by build")
        keys.append(k)
    return keys


@jobs.handler("check_assets")
def check_assets(db: Session, job: Job) -> dict:
    p = job.payload
    b = db.get(Build, uuid.UUID(p["build_id"]))
    results = {}
    for a in db.scalars(select(Asset).where(Asset.version_id == b.version_id, Asset.node_id == p["node"],
                                            Asset.language == p["language"], Asset.level == p["level"])):
        issues = list(a.content.get("issues", [])) if isinstance(a.content, dict) else []
        if a.content.get("skeleton"):
            issues.append("needs faculty authoring")
        if not a.source_refs and a.origin in ("ai", "fixture"):
            issues.append("no source spans: claims cannot be verified")
        a.checks = {"passed": not issues, "issues": issues, "job": str(job.id)}
        if issues and a.status == "draft":
            a.status = "needs_review"
        results[a.key] = a.checks["passed"]
    return {"checked": results}


def totals(db: Session, b: Build) -> dict:
    js = list(db.scalars(select(Job).where(Job.build_id == b.id)))
    ids = [j.id for j in js]
    usage = db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_paise), 0)).where(ModelUsage.job_id.in_(ids))) if ids else 0
    settled = db.scalar(select(func.coalesce(func.sum(BudgetReservation.actual_paise), 0)).where(
        BudgetReservation.job_id.in_(ids), BudgetReservation.status == "settled")) if ids else 0
    calls = db.scalar(select(func.count()).select_from(ModelUsage).where(ModelUsage.job_id.in_(ids))) if ids else 0
    by = {}
    for j in js:
        by[j.status] = by.get(j.status, 0) + 1
    return {"jobs": len(js), "by_status": by, "model_calls": calls, "usage_paise": str(Decimal(usage)),
            "settled_paise": str(Decimal(settled)), "reconciled": Decimal(usage) == Decimal(settled)}
