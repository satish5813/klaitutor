import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import curriculum, graph, outcomes
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import (Course, CourseVersion, KnowledgeEdge, KnowledgeNode, Mapping, Outcome, OutcomeLink,
                        SourceDocument, SourcePage)
from app.routes.courses import can_write, load_course, load_version
from app.security import Principal, audit, require_staff

router = APIRouter(tags=["curriculum"])


def version_summary(v: CourseVersion) -> dict:
    return {"id": str(v.id), "course_id": str(v.course_id), "number": v.number, "status": v.status, "label": v.label,
            "is_demo": v.is_demo}


@router.get("/versions/{version_id}/outline")
def get_outline(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    nodes, edges = curriculum.nodes_edges(db, v.id)
    return {"version": version_summary(v), "nodes": [curriculum.node_dict(n) for n in nodes],
            "counts": {k: sum(1 for n in nodes if n.kind == k) for k in curriculum.LEVELS},
            "pending": sum(1 for n in nodes if n.attrs.get("pending")),
            "inferred": sum(1 for n in nodes if n.attrs.get("inferred"))}


class NodeIn(BaseModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._\-:]+$")
    kind: str
    name: str = Field(min_length=1, max_length=300)
    name_te: str | None = Field(default=None, max_length=300)
    parent: str | None = None
    position: int = 0
    attrs: dict = Field(default_factory=dict)


class OutlineIn(BaseModel):
    nodes: list[NodeIn] = Field(max_length=2000)
    drop_dangling: bool = False


def _check_outline(nodes: list[NodeIn]) -> list[dict]:
    ids = [n.id for n in nodes]
    problems = [{"code": "duplicate_id", "ref": i} for i in {i for i in ids if ids.count(i) > 1}]
    byid = {n.id: n for n in nodes}
    roots = [n for n in nodes if n.parent is None]
    if len(roots) != 1 or roots[0].kind != "course":
        problems.append({"code": "root", "ref": "", "detail": "Exactly one course root without a parent is required"})
    for n in nodes:
        if n.kind not in curriculum.LEVELS:
            problems.append({"code": "invalid_kind", "ref": n.id})
        if n.parent and n.parent not in byid:
            problems.append({"code": "missing_parent", "ref": n.id, "detail": n.parent})
        seen, cur = set(), n
        while cur and cur.parent:
            if cur.id in seen:
                problems.append({"code": "parent_cycle", "ref": n.id})
                break
            seen.add(cur.id)
            cur = byid.get(cur.parent)
    return problems


@router.put("/versions/{version_id}/outline")
def put_outline(version_id: uuid.UUID, body: OutlineIn, request: Request, db: Session = Depends(get_db),
                p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    if problems := _check_outline(body.nodes):
        raise ApiError(422, "invalid_outline", "The outline has problems", {"problems": problems})
    ids = {n.id for n in body.nodes}
    old_edges = list(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.type != "contains")))
    dangling = [curriculum.edge_dict(e) for e in old_edges if e.source_id not in ids or e.target_id not in ids]
    if dangling and not body.drop_dangling:
        raise ApiError(409, "dangling_edges", "Removing these nodes would leave dependency links pointing nowhere",
                       {"edges": dangling})
    before, _ = curriculum.nodes_edges(db, v.id)
    db.execute(delete(KnowledgeNode).where(KnowledgeNode.version_id == v.id))
    db.execute(delete(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.type == "contains"))
    for e in old_edges:
        if e.source_id not in ids or e.target_id not in ids:
            db.delete(e)
    for n in body.nodes:
        db.add(KnowledgeNode(tenant_id=v.tenant_id, version_id=v.id, external_id=n.id, kind=n.kind, name=n.name,
                             name_te=n.name_te, parent_external_id=n.parent, position=n.position, attrs=n.attrs))
        if n.parent:
            db.add(KnowledgeEdge(tenant_id=v.tenant_id, version_id=v.id, source_id=n.parent, target_id=n.id, type="contains"))
    db.flush()
    after, _ = curriculum.nodes_edges(db, v.id)
    change = curriculum.diff(before, after)
    audit(db, request, p, "outline.update", "course_version", v.id, **change, dropped_edges=len(dangling))
    db.commit()
    return {"ok": True, "change": change}


@router.post("/versions/{version_id}/outline/import")
def import_outline(version_id: uuid.UUID, spec: dict, request: Request, db: Session = Depends(get_db),
                   p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    if not isinstance(spec.get("nodes"), list) or not isinstance(spec.get("modules"), list) or "code" not in spec:
        raise ApiError(422, "invalid_spec", "Expected {code, title, modules[], nodes[]}")
    result = curriculum.import_course_json(db, v, spec)
    audit(db, request, p, "outline.import", "course_version", v.id, **result)
    db.commit()
    return result


class ParseIn(BaseModel):
    source_ids: list[uuid.UUID] = Field(default_factory=list)


@router.post("/versions/{version_id}/outline/parse")
def parse_outline(version_id: uuid.UUID, body: ParseIn, request: Request, db: Session = Depends(get_db),
                  p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    course = db.get(Course, v.course_id)
    q = select(SourceDocument).where(SourceDocument.course_id == course.id)
    if body.source_ids:
        q = q.where(SourceDocument.id.in_(body.source_ids))
    docs = list(db.scalars(q))
    usable = [d for d in docs if d.status == "extracted"]
    skipped = [{"id": str(d.id), "filename": d.filename, "status": d.status} for d in docs if d.status != "extracted"]
    if not usable:
        raise ApiError(409, "no_usable_sources", "No reviewed, extracted sources to parse", {"skipped": skipped})
    pages = [{"page_no": pg.page_no, "text": pg.text, "corrected_text": pg.corrected_text, "tables": pg.tables}
             for d in usable for pg in db.scalars(select(SourcePage).where(SourcePage.document_id == d.id)
                                                  .order_by(SourcePage.page_no))]
    parsed = curriculum.parse_outline(pages)
    result = curriculum.outline_from_parse(db, v, parsed, course.code, course.title)
    result["skipped_sources"] = skipped
    result["ai_used"] = False  # ambiguous blocks stay flagged for staff unless the model gateway is enabled
    result["ambiguous_blocks"] = parsed["ambiguous"][:50]
    audit(db, request, p, "outline.parse", "course_version", v.id, concepts=result["concepts"])
    db.commit()
    return result


class MergeIn(BaseModel):
    keep: str
    remove: str


@router.post("/versions/{version_id}/outline/merge")
def merge_nodes(version_id: uuid.UUID, body: MergeIn, request: Request, db: Session = Depends(get_db),
                p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    nodes = {n.external_id: n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id))}
    if body.keep not in nodes or body.remove not in nodes or body.keep == body.remove:
        raise ApiError(422, "invalid_merge", "Choose two different existing nodes")
    for e in db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id)):
        s = body.keep if e.source_id == body.remove else e.source_id
        t = body.keep if e.target_id == body.remove else e.target_id
        if (s, t) != (e.source_id, e.target_id):
            if s == t or db.scalar(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.source_id == s,
                                                                KnowledgeEdge.target_id == t, KnowledgeEdge.type == e.type)):
                db.delete(e)
            else:
                e.source_id, e.target_id = s, t
    for n in nodes.values():
        if n.parent_external_id == body.remove:
            n.parent_external_id = body.keep
    keep = nodes[body.keep]
    keep.attrs = {**keep.attrs, "merged_from": [*keep.attrs.get("merged_from", []), body.remove]}
    db.delete(nodes[body.remove])
    db.flush()
    _, edges = curriculum.nodes_edges(db, v.id)
    if cyc := graph.find_cycle([(e.source_id, e.target_id) for e in edges if e.type == "requires"]):
        db.rollback()
        raise ApiError(422, "hard_cycle", "Merging would create a prerequisite cycle", {"path": cyc})
    audit(db, request, p, "outline.merge", "course_version", v.id, keep=body.keep, remove=body.remove)
    db.commit()
    return {"ok": True}


class SplitPart(BaseModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._\-:]+$")
    name: str = Field(min_length=1, max_length=300)


class SplitIn(BaseModel):
    node: str
    parts: list[SplitPart] = Field(min_length=2, max_length=10)


@router.post("/versions/{version_id}/outline/split")
def split_node(version_id: uuid.UUID, body: SplitIn, request: Request, db: Session = Depends(get_db),
               p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    nodes = {n.external_id: n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id))}
    src = nodes.get(body.node)
    if not src:
        raise not_found("node")
    if any(pt.id in nodes and pt.id != body.node for pt in body.parts):
        raise ApiError(409, "duplicate_id", "A part uses an ID that already exists")
    edges = list(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id)))
    for i, pt in enumerate(body.parts):
        if pt.id == body.node:
            src.name = pt.name
            continue
        db.add(KnowledgeNode(tenant_id=v.tenant_id, version_id=v.id, external_id=pt.id, kind=src.kind, name=pt.name,
                             parent_external_id=src.parent_external_id, position=src.position + i,
                             attrs={**src.attrs, "split_from": body.node, "pending": sorted({*src.attrs.get("pending", []), "review_split"})}))
        for e in edges:  # parts inherit the original links; staff prune them afterwards
            if e.target_id == body.node:
                db.add(KnowledgeEdge(tenant_id=v.tenant_id, version_id=v.id, source_id=e.source_id, target_id=pt.id, type=e.type,
                                     min_btl=e.min_btl, evidence=f"inherited from split of {body.node}"))
            elif e.source_id == body.node and e.type != "contains":
                db.add(KnowledgeEdge(tenant_id=v.tenant_id, version_id=v.id, source_id=pt.id, target_id=e.target_id, type=e.type,
                                     min_btl=e.min_btl, evidence=f"inherited from split of {body.node}"))
    if body.node not in {pt.id for pt in body.parts}:
        for e in edges:
            if body.node in (e.source_id, e.target_id):
                db.delete(e)
        db.delete(src)
    audit(db, request, p, "outline.split", "course_version", v.id, node=body.node, parts=[pt.id for pt in body.parts])
    db.commit()
    return {"ok": True}


@router.get("/versions/{version_id}/outline/diff")
def outline_diff(version_id: uuid.UUID, against: uuid.UUID, db: Session = Depends(get_db),
                 p: Principal = Depends(require_staff)):
    v, other = load_version(db, p, version_id), load_version(db, p, against)
    if v.course_id != other.course_id:
        raise ApiError(422, "different_course", "Compare versions of the same course")
    return curriculum.diff(curriculum.nodes_edges(db, other.id)[0], curriculum.nodes_edges(db, v.id)[0])


@router.post("/courses/{course_id}/versions", status_code=201)
def new_version(course_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    c = load_course(db, p, course_id, write=True)
    latest = db.scalar(select(CourseVersion).where(CourseVersion.course_id == c.id).order_by(CourseVersion.number.desc()))
    if latest.status == "draft":
        raise ApiError(409, "draft_exists", "Finish or discard the current draft first", {"version_id": str(latest.id)})
    nv = curriculum.clone_version(db, latest)
    audit(db, request, p, "version.create", "course_version", nv.id, based_on=str(latest.id))
    db.commit()
    return version_summary(nv)


# ---------------------------------------------------------------- 06 graph
@router.get("/versions/{version_id}/graph")
def get_graph(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    nodes, edges = curriculum.nodes_edges(db, v.id)
    return {"version": version_summary(v), "nodes": [curriculum.node_dict(n) for n in nodes],
            "edges": [curriculum.edge_dict(e) for e in edges]}


class EdgeIn(BaseModel):
    source_id: str = Field(min_length=1, max_length=80)
    target_id: str = Field(min_length=1, max_length=80)
    type: str
    min_btl: int | None = None
    evidence: str = Field(default="", max_length=1000)
    status: str = Field(default="proposed", pattern="^(proposed|approved)$")


class GraphIn(BaseModel):
    edges: list[EdgeIn] = Field(max_length=5000)


def _shared_ids(db: Session, p: Principal, course_id) -> set[str]:
    """Approved nodes from other courses' published versions, addressable as CODE:ID."""
    rows = db.execute(select(Course.code, KnowledgeNode.external_id).join(CourseVersion, CourseVersion.course_id == Course.id)
                      .join(KnowledgeNode, KnowledgeNode.version_id == CourseVersion.id)
                      .where(Course.tenant_id == p.tenant_id, Course.id != course_id, CourseVersion.status == "published"))
    return {f"{code}:{ext}" for code, ext in rows}


@router.put("/versions/{version_id}/graph")
def put_graph(version_id: uuid.UUID, body: GraphIn, request: Request, db: Session = Depends(get_db),
              p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    nodes, edges = curriculum.nodes_edges(db, v.id)
    ids = {n.external_id for n in nodes}
    contains = [curriculum.edge_dict(e) for e in edges if e.type == "contains"]
    new = [e.model_dump() for e in body.edges if e.type != "contains"]
    external = {e[s] for e in new for s in ("source_id", "target_id") if ":" in e[s]}
    shared = _shared_ids(db, p, v.course_id) if external else set()
    if problems := graph.validate_edges(ids, contains + new, shared):
        raise ApiError(422, "invalid_graph", "The dependency graph has problems", {"problems": problems})
    db.execute(delete(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id, KnowledgeEdge.type != "contains"))
    for e in new:
        db.add(KnowledgeEdge(tenant_id=v.tenant_id, version_id=v.id, **e))
    audit(db, request, p, "graph.update", "course_version", v.id, edges=len(new))
    db.commit()
    return {"ok": True, "edges": len(new)}


@router.get("/graph/shared-nodes")
def shared_nodes(q: str = "", course_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                 p: Principal = Depends(require_staff)):
    rows = db.execute(select(Course.code, KnowledgeNode.external_id, KnowledgeNode.name, KnowledgeNode.kind)
                      .join(CourseVersion, CourseVersion.course_id == Course.id)
                      .join(KnowledgeNode, KnowledgeNode.version_id == CourseVersion.id)
                      .where(Course.tenant_id == p.tenant_id, CourseVersion.status == "published",
                             KnowledgeNode.kind.in_(("concept", "foundation", "competency")),
                             KnowledgeNode.name.ilike(f"%{q[:80]}%"))
                      .where(Course.id != course_id if course_id else True).limit(50))
    return [{"ref": f"{c}:{e}", "course": c, "id": e, "name": n, "kind": k} for c, e, n, k in rows]


# ---------------------------------------------------------------- 07 outcomes
@router.get("/versions/{version_id}/mappings")
def get_mappings(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    m = outcomes.matrix(db, v)
    m["blockers"] = outcomes.publication_blockers(db, v)
    m["version"] = version_summary(v)
    return m


class OutcomeRow(BaseModel):
    kind: str = Field(pattern="^(CO|PO|PSO)$")
    code: str = Field(min_length=1, max_length=20)
    text: str = Field(default="", max_length=2000)
    target_btl: int | None = Field(default=None, ge=1, le=6)
    official: bool = False
    source: str = Field(default="", max_length=500)


class LinkRow(BaseModel):
    co: str
    po: str
    strength: int = Field(ge=1, le=3)
    approved: bool = False


class MapRow(BaseModel):
    target_type: str = Field(pattern="^(concept|slide|exercise|question|rubric_criterion)$")
    target_ref: str = Field(min_length=1, max_length=120)
    knowledge_id: str | None = None
    co_code: str | None = None
    btl: int | None = Field(default=None, ge=1, le=6)
    required: bool = True
    source: str = Field(default="", max_length=500)


class MappingsIn(BaseModel):
    outcomes: list[OutcomeRow] = Field(default_factory=list, max_length=200)
    links: list[LinkRow] = Field(default_factory=list, max_length=2000)
    mappings: list[MapRow] = Field(default_factory=list, max_length=5000)


@router.put("/versions/{version_id}/mappings")
def put_mappings(version_id: uuid.UUID, body: MappingsIn, request: Request, db: Session = Depends(get_db),
                 p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    for o in body.outcomes:
        if o.official and (o.kind == "CO" or not o.source.strip()):
            raise ApiError(422, "official_requires_source",
                           "Only PO/PSO codes confirmed from a cited institutional document can be marked official")
        if o.official and not p.tenant_role("admin"):
            raise forbidden("Only an administrator can confirm official PO/PSO codes")
        row = db.scalar(select(Outcome).where(Outcome.version_id == v.id, Outcome.kind == o.kind, Outcome.code == o.code))
        if row is None:
            row = Outcome(tenant_id=v.tenant_id, version_id=v.id, kind=o.kind, code=o.code)
            db.add(row)
        row.text, row.target_btl, row.official, row.source = o.text, o.target_btl, o.official, o.source
    db.flush()
    codes = {(o.kind, o.code) for o in db.scalars(select(Outcome).where(Outcome.version_id == v.id))}
    node_ids = {n for (n,) in db.execute(select(KnowledgeNode.external_id).where(KnowledgeNode.version_id == v.id))}
    for lk in body.links:
        if ("CO", lk.co) not in codes or not ({("PO", lk.po), ("PSO", lk.po)} & codes):
            raise ApiError(422, "unknown_outcome", f"Link {lk.co}->{lk.po} refers to an unknown outcome")
        row = db.scalar(select(OutcomeLink).where(OutcomeLink.version_id == v.id, OutcomeLink.co_code == lk.co,
                                                  OutcomeLink.po_code == lk.po))
        if row is None:
            row = OutcomeLink(tenant_id=v.tenant_id, version_id=v.id, co_code=lk.co, po_code=lk.po)
            db.add(row)
        row.strength, row.approved = lk.strength, lk.approved
    for m in body.mappings:
        if m.knowledge_id and m.knowledge_id not in node_ids:
            raise ApiError(422, "unknown_knowledge_id", f"{m.knowledge_id} is not in this version")
        if m.co_code and ("CO", m.co_code) not in codes:
            raise ApiError(422, "unknown_outcome", f"{m.co_code} is not defined")
        curriculum._upsert_mapping(db, v, m.target_type, m.target_ref, knowledge_id=m.knowledge_id, co_code=m.co_code,
                                   btl=m.btl, required=m.required, source=m.source)
    audit(db, request, p, "mappings.update", "course_version", v.id, outcomes=len(body.outcomes), links=len(body.links),
          mappings=len(body.mappings))
    db.commit()
    return get_mappings(version_id, db, p)


@router.get("/versions/{version_id}/publication-check")
def publication_check(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    blockers = outcomes.publication_blockers(db, v)
    return {"official_ready": not blockers, "blockers": blockers, "demo_allowed": v.is_demo}


@router.get("/mappings/kinds")
def mapping_kinds(p: Principal = Depends(require_staff)):
    return {"target_types": ["concept", "slide", "exercise", "question", "rubric_criterion"],
            "edge_types": list(graph.TYPES), "node_kinds": list(curriculum.LEVELS), "can_write": can_write(p)}


__all__ = ["Mapping", "router"]
