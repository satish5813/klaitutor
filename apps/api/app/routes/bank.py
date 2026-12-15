"""Step 13: question bank, rubrics, blueprints and discipline weights. Answer keys never leave staff endpoints."""
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import bank, builds, gateway, policy
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import Blueprint, Course, CourseVersion, Item, KnowledgeNode, Rubric
from app.routes.courses import load_course, load_version
from app.security import Principal, audit, require, require_staff

router = APIRouter(tags=["bank"])
AUTHORS = ("admin", "coordinator", "faculty")


def _writable(db: Session, p: Principal, version_id) -> CourseVersion:
    if not p.any_role(*AUTHORS):
        raise forbidden()
    v = load_version(db, p, version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen. Author in a new draft version.")
    return v


def _settings(db: Session, v: CourseVersion) -> dict:
    return (db.get(Course, v.course_id).settings or {}).get("assessment", {})


def _rubric_ids(db: Session, vid) -> set[str]:
    return set(db.scalars(select(Rubric.external_id).where(Rubric.version_id == vid)))


def item_out(i: Item) -> dict:
    return {c: getattr(i, c) for c in ("external_id", "revision", "type", "knowledge_ids", "co_code", "po_ref", "btl", "difficulty", "duration_s",
                                       "marks", "dimension", "context", "is_transfer", "mode", "stem", "scoring", "hints", "alternates",
                                       "rubric_id", "source", "status", "variant_of", "is_demo")} | {"id": str(i.id), "version_id": str(i.version_id)}


class ItemIn(BaseModel):
    external_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.\-]+$")
    type: str
    knowledge_ids: list[str] = Field(min_length=1)
    co_code: str | None = None
    po_ref: str | None = None
    btl: int = 2
    difficulty: int = 2
    duration_s: int = Field(default=90, ge=10, le=4 * 3600)
    marks: float = 1
    dimension: str = "application"
    context: str = ""
    is_transfer: bool = False
    mode: str = "both"
    stem: dict
    scoring: dict
    hints: list[str] = []
    alternates: list[str] = []
    rubric_id: str | None = None
    source: str = Field(default="", max_length=500)


def _validate(db: Session, v: CourseVersion, data: dict) -> None:
    problems = bank.validate_item(data, _rubric_ids(db, v.id), set(_settings(db, v).get("disabled_types", [])))
    if problems:
        raise ApiError(422, "invalid_item", "The item failed validation", {"problems": problems})


@router.get("/versions/{version_id}/items")
def list_items(version_id: uuid.UUID, node: str | None = None, type: str | None = None, mode: str | None = None,
               db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    q = select(Item).where(Item.version_id == v.id)
    if node:
        q = q.where(Item.knowledge_ids.contains([node]))
    if type:
        q = q.where(Item.type == type)
    if mode:
        q = q.where(Item.mode.in_((mode, "both")))
    return [item_out(i) for i in db.scalars(q.order_by(Item.status == "rejected", Item.external_id))]


@router.post("/versions/{version_id}/items", status_code=201)
def create_item(version_id: uuid.UUID, body: ItemIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = _writable(db, p, version_id)
    if db.scalar(select(Item.id).where(Item.version_id == v.id, Item.external_id == body.external_id)):
        raise ApiError(409, "item_exists", "An item with this ID already exists")
    _validate(db, v, body.model_dump())
    i = Item(tenant_id=v.tenant_id, version_id=v.id, status="draft", **body.model_dump())
    db.add(i)
    db.flush()
    audit(db, request, p, "item.create", "item", i.id, external_id=i.external_id)
    db.commit()
    return item_out(i)


def _item(db: Session, p: Principal, item_id: uuid.UUID) -> Item:
    i = db.get(Item, item_id)
    if not i or i.tenant_id != p.tenant_id:
        raise not_found("item")
    return i


@router.put("/items/{item_id}")
def update_item(item_id: uuid.UUID, body: ItemIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    i = _item(db, p, item_id)
    v = _writable(db, p, i.version_id)
    if body.external_id != i.external_id:
        raise ApiError(422, "id_immutable", "Item IDs are stable; create a new item instead")
    _validate(db, v, body.model_dump())
    for k, val in body.model_dump().items():
        setattr(i, k, val)
    i.revision += 1
    i.status = "draft"  # every revision needs review again
    audit(db, request, p, "item.update", "item", i.id, revision=i.revision)
    db.commit()
    return item_out(i)


class VariantIn(BaseModel):
    count: int = Field(default=5, ge=1, le=50)


@router.post("/items/{item_id}/variants", status_code=201)
def make_variants(item_id: uuid.UUID, body: VariantIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Expand a parametric numeric item. Each variant's answer is computed by code and re-validated before saving."""
    i = _item(db, p, item_id)
    v = _writable(db, p, i.version_id)
    if i.type != "numeric" or not (i.scoring or {}).get("params"):
        raise ApiError(422, "not_parametric", "Only numeric items with parameters and a formula have variants")
    base = item_out(i)
    existing = {x.stem.get("text") for x in db.scalars(select(Item).where(Item.version_id == v.id, Item.variant_of == i.external_id))}
    created, rejected, n = [], [], len(existing)
    for var in bank.variants(base, body.count + len(existing)):
        if var["stem"]["text"] in existing:
            continue
        if problems := bank.validate_item(var, _rubric_ids(db, v.id)):
            rejected.append({"text": var["stem"]["text"], "problems": problems})
            continue
        n += 1
        fields = {k: var[k] for k in ItemIn.model_fields if k != "external_id"}
        new = Item(tenant_id=v.tenant_id, version_id=v.id, external_id=f"{i.external_id}-v{n}", status="draft", variant_of=i.external_id,
                   is_demo=i.is_demo, **fields)
        db.add(new)
        created.append(new)
        if len(created) >= body.count:
            break
    db.flush()
    audit(db, request, p, "item.variants", "item", i.id, created=len(created), rejected=len(rejected))
    db.commit()
    return {"created": [item_out(x) for x in created], "rejected": rejected}


class GenIn(BaseModel):
    knowledge_id: str
    type: str = "mcq"
    count: int = Field(default=3, ge=1, le=10)


@router.post("/versions/{version_id}/items/generate", status_code=201)
def generate_items(version_id: uuid.UUID, body: GenIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Model-drafted items. Every draft runs through the same validators; failures are returned, never saved."""
    v = _writable(db, p, version_id)
    try:
        out = draft_items(db, v, body.knowledge_id, body.type, body.count)
    except gateway.AiUnavailable as e:
        db.commit()
        raise ApiError(503, "ai_unavailable", f"{e}. Write items by hand or use parametric variants.")
    audit(db, request, p, "item.generate", "version", v.id, created=len(out["created"]), rejected=len(out["rejected"]))
    db.commit()
    return out


def draft_items(db: Session, v: CourseVersion, knowledge_id: str, type: str = "mcq", count: int = 3) -> dict:
    """Model-drafted items for one topic, saved as drafts after the validators. Raises gateway.AiUnavailable."""
    body = GenIn(knowledge_id=knowledge_id, type=type, count=count)
    node = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.external_id == body.knowledge_id))
    spans = builds.spans_for(db, v, node) if node else []
    r = gateway.generate(db, tenant_id=v.tenant_id, template="bank", purpose="bank:draft", course_id=v.course_id, spans=spans,
                         inputs={"cell": body.model_dump(), "node_name": node.name if node else body.knowledge_id})
    rids, created, rejected = _rubric_ids(db, v.id), [], []
    for g in (r.data or {}).get("items", [])[: body.count]:
        data = {"type": g["type"], "knowledge_ids": g["knowledge_ids"] or [body.knowledge_id], "btl": 2, "difficulty": g["difficulty"], "marks": 1,
                "stem": {"text": g["stem"], **({"options": g["options"]} if g["options"] else {})},
                "scoring": {"key": g["key"], "solution": g["solution"], "misconceptions": g["misconception_ids"]}}
        if problems := bank.validate_item(data, rids, set(_settings(db, v).get("disabled_types", []))):
            rejected.append({"stem": g["stem"][:200], "problems": problems})
            continue
        it = Item(tenant_id=v.tenant_id, version_id=v.id, external_id=f"AI-{body.knowledge_id}-{uuid.uuid4().hex[:6]}", status="draft",
                  source=f"model draft ({r.provider}) from {', '.join(f'{x['source']} p{x['page']}' for x in spans) or 'no source passage'}; needs review",
                  **data)
        db.add(it)
        created.append(it)
    db.flush()
    return {"created": [item_out(x) for x in created], "rejected": rejected, "issues": r.issues}


# ---------------------------------------------------------------- rubrics
class Criterion(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=500)
    max: float = Field(gt=0)
    dimension: str = "application"
    knowledge_id: str | None = None


class RubricIn(BaseModel):
    external_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    criteria: list[Criterion] = Field(min_length=1)


@router.get("/versions/{version_id}/rubrics")
def list_rubrics(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    return [{"id": str(r.id), "external_id": r.external_id, "title": r.title, "criteria": r.criteria,
             "total": sum(c["max"] for c in r.criteria)} for r in db.scalars(select(Rubric).where(Rubric.version_id == v.id).order_by(Rubric.external_id))]


@router.post("/versions/{version_id}/rubrics", status_code=201)
def upsert_rubric(version_id: uuid.UUID, body: RubricIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = _writable(db, p, version_id)
    if len({c.id for c in body.criteria}) != len(body.criteria):
        raise ApiError(422, "duplicate_criteria", "Criterion ids must be unique")
    r = db.scalar(select(Rubric).where(Rubric.version_id == v.id, Rubric.external_id == body.external_id))
    if r is None:
        r = Rubric(tenant_id=v.tenant_id, version_id=v.id, external_id=body.external_id, title=body.title)
        db.add(r)
    r.title, r.criteria = body.title, [c.model_dump() for c in body.criteria]
    db.flush()
    audit(db, request, p, "rubric.save", "rubric", r.id)
    db.commit()
    return {"id": str(r.id), "external_id": r.external_id, "title": r.title, "criteria": r.criteria}


# ---------------------------------------------------------------- blueprints
class BlueprintIn(BaseModel):
    external_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    kind: str = Field(pattern="^(micro|topic|module|major|final|diagnostic)$")
    controlled: bool = False
    cells: list[dict] = Field(min_length=1)
    total_marks: float = 0
    duration_min: int = Field(default=30, ge=1, le=600)
    max_attempts: int | None = Field(default=None, ge=1)
    settings: dict = {}


def bp_out(b: Blueprint, problems=None) -> dict:
    return {c: getattr(b, c) for c in ("external_id", "title", "kind", "controlled", "cells", "total_marks", "duration_min", "max_attempts", "settings")} | {
        "id": str(b.id), "version_id": str(b.version_id), **({"problems": problems} if problems is not None else {})}


def _bp_problems(db: Session, v: CourseVersion, data: dict) -> list[dict]:
    items = [item_out(i) for i in db.scalars(select(Item).where(Item.version_id == v.id))]
    return bank.check_blueprint(data, items, _settings(db, v).get("weights"))


@router.get("/versions/{version_id}/blueprints")
def list_blueprints(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    rows = db.scalars(select(Blueprint).where(Blueprint.version_id == v.id).order_by(Blueprint.external_id))
    return [bp_out(b, _bp_problems(db, v, bp_out(b))) for b in rows]


@router.post("/versions/{version_id}/blueprints", status_code=201)
def upsert_blueprint(version_id: uuid.UUID, body: BlueprintIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = _writable(db, p, version_id)
    data = body.model_dump()
    hard = [x for x in _bp_problems(db, v, data) if x["code"] in ("impossible_total", "empty_blueprint", "unbounded_controlled")]
    if hard:
        raise ApiError(422, "invalid_blueprint", "The blueprint cannot be satisfied", {"problems": hard})
    b = db.scalar(select(Blueprint).where(Blueprint.version_id == v.id, Blueprint.external_id == body.external_id))
    if b is None:
        b = Blueprint(tenant_id=v.tenant_id, version_id=v.id, external_id=body.external_id, title=body.title, kind=body.kind)
        db.add(b)
    for k, val in data.items():
        setattr(b, k, val)
    db.flush()
    audit(db, request, p, "blueprint.save", "blueprint", b.id)
    db.commit()
    return bp_out(b, _bp_problems(db, v, data))


@router.get("/blueprints/{blueprint_id}/check")
def blueprint_check(blueprint_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    b = db.get(Blueprint, blueprint_id)
    if not b or b.tenant_id != p.tenant_id:
        raise not_found("blueprint")
    return {"problems": _bp_problems(db, db.get(CourseVersion, b.version_id), bp_out(b))}


# ---------------------------------------------------------------- discipline settings
class AssessSettings(BaseModel):
    weights: dict[str, float]
    disabled_types: list[str] = []


@router.get("/courses/{course_id}/assessment-settings")
def get_assess(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    c = load_course(db, p, course_id)
    return {"discipline": c.discipline, **(c.settings or {}).get("assessment", {"weights": {}, "disabled_types": []})}


@router.put("/courses/{course_id}/assessment-settings")
def put_assess(course_id: uuid.UUID, body: AssessSettings, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    c = load_course(db, p, course_id, write=True)
    problems = bank.check_weights(body.weights)
    if bad := [t for t in body.disabled_types if t not in bank.TYPES]:
        problems.append({"code": "invalid_type", "message": f"unknown types {bad}"})
    if clash := [t for t in body.disabled_types if body.weights.get(t, 0) > 0]:
        problems.append({"code": "disabled_has_weight", "message": f"disabled types cannot carry weight: {clash}"})
    if problems:
        raise ApiError(422, "invalid_settings", "Assessment settings are invalid", {"problems": problems})
    c.settings = {**(c.settings or {}), "assessment": body.model_dump()}
    audit(db, request, p, "course.assessment_settings", "course", c.id, **body.model_dump())
    db.commit()
    return {"discipline": c.discipline, **body.model_dump()}


# ---------------------------------------------------------------- mastery policy (rules input; coordinator decision)
class MasteryPolicy(BaseModel):
    applicable: list[str] = Field(min_length=1)
    critical: list[str] = ["application"]
    threshold: int = Field(default=85, ge=50, le=100)
    critical_min: int = Field(default=75, ge=50, le=100)
    unaided_successes: int = Field(default=2, ge=1, le=5)
    require_transfer: bool = True


@router.get("/courses/{course_id}/mastery-policy")
def get_mastery(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    c = load_course(db, p, course_id)
    cfg = policy.config((c.settings or {}).get("policy"))
    return {"policy_version": policy.VERSION, "dimensions": list(policy.DIMS), **{k: cfg[k] for k in MasteryPolicy.model_fields}}


@router.put("/courses/{course_id}/mastery-policy")
def put_mastery(course_id: uuid.UUID, body: MasteryPolicy, request: Request, db: Session = Depends(get_db),
                p: Principal = Depends(require("admin", "coordinator"))):
    """Which evidence dimensions this course assesses. A dimension the course never assesses would otherwise block
    verification for ever; changing this is a rule decision and is audited."""
    c = load_course(db, p, course_id, write=True)
    if bad := sorted(set(body.applicable + body.critical) - set(policy.DIMS)):
        raise ApiError(422, "invalid_policy", f"Unknown dimensions: {', '.join(bad)}")
    if not set(body.critical) <= set(body.applicable):
        raise ApiError(422, "invalid_policy", "Critical dimensions must be assessed")
    before = (c.settings or {}).get("policy")
    c.settings = {**(c.settings or {}), "policy": body.model_dump()}
    audit(db, request, p, "course.mastery_policy", "course", c.id, before=before, after=body.model_dump())
    db.commit()
    return {"policy_version": policy.VERSION, "dimensions": list(policy.DIMS), **body.model_dump()}
