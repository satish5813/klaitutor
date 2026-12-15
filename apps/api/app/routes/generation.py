import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import aiconfig, assets, autopilot, builds, gateway, intake, jobs
from app.db import get_db
from app.errors import ApiError, forbidden, not_found
from app.models import AiSetting, Asset, AssetVersion, Budget, Build, Job, KnowledgeNode, ModelUsage, ProviderPrice
from app.prompts import SYSTEM_RULES_VERSION, TEMPLATES
from app.routes.courses import can_write, load_course, load_version
from app.security import Principal, audit, require, require_staff

router = APIRouter(tags=["generation"])


class BuildIn(BaseModel):
    version_id: uuid.UUID
    node_ids: list[str] = Field(min_length=1, max_length=200)
    language: str = Field(default="en", pattern="^(en|te)$")
    depth: str = Field(default="standard", pattern="^(foundation|standard|advanced)$")
    formats: list[str] = Field(default_factory=lambda: ["lesson", "slides"])
    prerequisites: bool = False  # also prepare material for every topic these need first
    budget_paise: int | None = Field(default=None, ge=0)


def _check(db: Session, p: Principal, body: BuildIn):
    v = load_version(db, p, body.version_id, write=True)
    bad = [f for f in body.formats if f not in builds.FORMATS]
    if bad or not body.formats:
        raise ApiError(422, "invalid_formats", f"Formats must be from {builds.FORMATS}. Teaching videos are not generated.")
    known = {n for (n,) in db.execute(select(KnowledgeNode.external_id).where(KnowledgeNode.version_id == v.id))}
    if missing := [n for n in body.node_ids if n not in known]:
        raise ApiError(422, "unknown_nodes", "Some nodes are not in this version", {"missing": missing})
    if not v.meta.get("structure_approved"):
        raise ApiError(409, "structure_not_approved", "Approve the course structure before generating material")
    return v


@router.post("/builds/estimate")
def build_estimate(body: BuildIn, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = _check(db, p, body)
    ids = builds.with_prerequisites(db, v, body.node_ids) if body.prerequisites else body.node_ids
    est = builds.estimate(db, v, ids, body.formats)
    est["added_prerequisites"] = [n for n in ids if n not in body.node_ids]
    if body.budget_paise is not None and est["cost_paise"] not in (None, "0") and Decimal(est["cost_paise"]) > body.budget_paise:
        est["notes"].append("Estimate exceeds the chosen budget for this build.")
    return est


@router.post("/builds", status_code=201)
def build_create(body: BuildIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = _check(db, p, body)
    b = builds.create(db, v, body.model_dump(mode="json"), p.id)
    audit(db, request, p, "build.create", "build", b.id, nodes=len(body.node_ids), formats=body.formats)
    db.commit()
    jobs.dispatch(*[j.id for j in db.scalars(select(Job).where(Job.build_id == b.id, Job.depends_on == []))])
    db.expire_all()
    return build_get(b.id, db, p)


@router.post("/versions/{version_id}/approve-structure")
def approve_structure(version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id, write=True)
    v.meta = {**v.meta, "structure_approved": True, "structure_approved_by": str(p.id)}
    audit(db, request, p, "structure.approve", "course_version", v.id)
    db.commit()
    return {"ok": True}


def _load_build(db: Session, p: Principal, build_id: uuid.UUID) -> Build:
    b = db.get(Build, build_id)
    if not b or b.tenant_id != p.tenant_id:
        raise not_found("build")
    return b


@router.get("/builds")
def build_list(version_id: uuid.UUID | None = None, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    q = select(Build).where(Build.tenant_id == p.tenant_id).order_by(Build.created_at.desc()).limit(50)
    if version_id:
        q = q.where(Build.version_id == version_id)
    return [{"id": str(b.id), "status": b.status, "options": b.options, "created_at": b.created_at.isoformat(),
             "totals": builds.totals(db, b)} for b in db.scalars(q)]


@router.get("/builds/{build_id}")
def build_get(build_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    b = _load_build(db, p, build_id)
    js = list(db.scalars(select(Job).where(Job.build_id == b.id).order_by(Job.created_at)))
    return {"id": str(b.id), "status": b.status, "options": b.options, "estimate": b.estimate, "totals": builds.totals(db, b),
            "jobs": [jobs.job_out(j) | {"payload": j.payload} for j in js]}


@router.post("/builds/{build_id}/{action}")
def build_action(build_id: uuid.UUID, action: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    if not can_write(p):
        raise forbidden()
    b = _load_build(db, p, build_id)
    if action == "pause" and b.status == "running":
        b.status = "paused"
    elif action == "resume" and b.status == "paused":
        b.status = "running"
    elif action == "cancel" and b.status in ("running", "paused"):
        b.status = "cancelled"
        for j in db.scalars(select(Job).where(Job.build_id == b.id, Job.status.in_(("queued", "blocked")))):
            j.status = "cancelled"
    else:
        raise ApiError(409, "invalid_transition", f"Cannot {action} a {b.status} build")
    audit(db, request, p, f"build.{action}", "build", b.id)
    db.commit()
    if action == "resume":
        done = {str(j.id) for j in db.scalars(select(Job).where(Job.build_id == b.id, Job.status == "succeeded"))}
        jobs.dispatch(*[j.id for j in db.scalars(select(Job).where(Job.build_id == b.id, Job.status == "queued"))
                        if set(j.depends_on) <= done])
    db.expire_all()  # jobs ran in their own sessions
    return build_get(b.id, db, p)


@router.post("/jobs/{job_id}/retry")
def job_retry(job_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    if not can_write(p):
        raise forbidden()
    j = db.get(Job, job_id)
    if not j or j.tenant_id != p.tenant_id:
        raise not_found("job")
    if j.status not in ("failed", "blocked", "cancelled"):
        raise ApiError(409, "not_retryable", f"Job is {j.status}")
    jobs.retry(db, j)
    if j.build_id and (b := db.get(Build, j.build_id)).status in ("done", "failed"):
        b.status = "running"
    audit(db, request, p, "job.retry", "job", j.id)
    db.commit()
    jobs.dispatch(j.id)
    db.refresh(j)
    return jobs.job_out(j)


# ---------------------------------------------------------------- 09 models and usage
@router.get("/admin/models")
def models_status(db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    pr = db.scalars(select(ProviderPrice).where(ProviderPrice.tenant_id == p.tenant_id).order_by(ProviderPrice.provider,
                                                                                                ProviderPrice.effective_from.desc()))
    return {"status": gateway.live_status(db, p.tenant_id), "rules_version": SYSTEM_RULES_VERSION,
            "templates": [{"name": k, "version": t["version"], "max_output": t["max_output"], "task": t["task"]} for k, t in TEMPLATES.items()],
            "prices": [{"id": str(x.id), "provider": x.provider, "model": x.model, "unit": x.unit, "paise_per_unit": str(x.paise_per_unit),
                        "effective_from": x.effective_from.isoformat(), "fx_basis": x.fx_basis, "tax_basis": x.tax_basis, "source": x.source}
                       for x in pr]}


class PriceIn(BaseModel):
    provider: str = Field(pattern="^(gemini|openai|speech|storage|compute)$")
    model: str = Field(min_length=1, max_length=120)
    unit: str = Field(pattern="^(input_token|cached_input_token|output_token|image|speech_minute|storage_gb_month|compute_hour)$")
    paise_per_unit: Decimal = Field(ge=0)
    effective_from: date
    fx_basis: str = Field(min_length=3, max_length=200)
    tax_basis: str = Field(default="", max_length=200)
    source: str = Field(min_length=3, max_length=300)


@router.post("/admin/prices", status_code=201)
def add_price(body: PriceIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    row = ProviderPrice(tenant_id=p.tenant_id, **body.model_dump())
    db.add(row)
    audit(db, request, p, "price.add", "provider_price", "", **body.model_dump(mode="json"))
    db.commit()
    return {"id": str(row.id)}


class DraftIn(BaseModel):
    version_id: uuid.UUID
    node_id: str
    template: str = Field(pattern="^(write|slides|alternatives|bank|review)$")
    language: str = Field(default="en", pattern="^(en|te)$")


@router.post("/drafts", status_code=201)
def create_draft(body: DraftIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, body.version_id, write=True)
    node = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.external_id == body.node_id))
    if not node:
        raise not_found("node")
    spans = builds.spans_for(db, v, node)
    try:
        r = gateway.generate(db, tenant_id=p.tenant_id, template=body.template, purpose="draft", course_id=v.course_id, spans=spans,
                             inputs={"node": node.external_id, "node_name": node.name, "language": body.language})
    except gateway.AiUnavailable as e:
        raise ApiError(503, "ai_unavailable", f"{e}. Author this material manually or use approved assets.")
    a, _ = assets.save(db, v, f"draft:{body.template}:{node.external_id}:{body.language}:{uuid.uuid4().hex[:6]}", node_id=node.external_id,
                       kind=f"draft_{body.template}", content={"draft": r.data, "issues": r.issues}, language=body.language,
                       origin="fixture" if r.provider == "fixture" else "ai", status="draft" if r.status == "ok" else "needs_review",
                       source_refs=[s["id"] for s in spans], user_id=p.id)
    audit(db, request, p, "model.draft", "asset", a.id, template=body.template, provider=r.provider, usage_id=r.usage_id)
    db.commit()
    return {"asset": assets.out(a), "status": r.status, "issues": r.issues, "provider": r.provider}


@router.get("/usage")
def usage(db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    rows = list(db.scalars(select(ModelUsage).where(ModelUsage.tenant_id == p.tenant_id).order_by(ModelUsage.created_at.desc()).limit(200)))
    tot = db.execute(select(ModelUsage.provider, func.count(), func.coalesce(func.sum(ModelUsage.cost_paise), 0))
                     .where(ModelUsage.tenant_id == p.tenant_id).group_by(ModelUsage.provider)).all()
    return {"totals": [{"provider": pr, "calls": n, "cost_paise": str(c)} for pr, n, c in tot],
            "rows": [{"id": str(u.id), "provider": u.provider, "model": u.model, "template": u.template, "template_version": u.template_version,
                      "purpose": u.purpose, "input_tokens": u.input_tokens, "cached_input_tokens": u.cached_input_tokens,
                      "output_tokens": u.output_tokens, "cost_paise": str(u.cost_paise), "outcome": u.outcome,
                      "created_at": u.created_at.isoformat()} for u in rows]}


# ---------------------------------------------------------------- asset versions (shared with step 10)
def load_asset(db: Session, p: Principal, asset_id: uuid.UUID) -> Asset:
    a = db.get(Asset, asset_id)
    if not a or a.tenant_id != p.tenant_id:
        raise not_found("asset")
    return a


class AssetEdit(BaseModel):
    content: dict
    note: str = Field(default="", max_length=500)


@router.put("/assets/{asset_id}")
def edit_asset(asset_id: uuid.UUID, body: AssetEdit, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    a = load_asset(db, p, asset_id)
    if not p.any_role("admin", "coordinator", "faculty"):
        raise forbidden()
    v = load_version(db, p, a.version_id)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen. Edit in a new draft version.")
    a, stale = assets.save(db, v, a.key, node_id=a.node_id, kind=a.kind, content=body.content, level=a.level, language=a.language,
                           method=a.method, origin="manual", status="draft", user_id=p.id, note=body.note)
    audit(db, request, p, "asset.edit", "asset", a.id, version=a.current_no, invalidated=stale)
    db.commit()
    return {"asset": assets.out(a), "invalidated": stale}


@router.get("/assets/{asset_id}/versions")
def asset_versions(asset_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    a = load_asset(db, p, asset_id)
    return [{"number": x.number, "note": x.note, "created_at": x.created_at.isoformat(), "content": x.content}
            for x in db.scalars(select(AssetVersion).where(AssetVersion.asset_id == a.id).order_by(AssetVersion.number.desc()))]


# ---------------------------------------------------------------- AI setup (Settings screen)
def _ai_view(db: Session, tid) -> dict:
    out = aiconfig.public(db, tid)
    model = out["gemini"]["model"]
    pr = gateway.prices(db, tid, "gemini", model) if model else {}
    out["checks"] = [
        {"key": "key", "label": "Provider key saved", "ok": out["gemini"]["key_set"]},
        {"key": "model", "label": "Model chosen", "ok": bool(model)},
        {"key": "price", "label": "Price for this model (below)", "ok": "input_token" in pr and "output_token" in pr},
        {"key": "budget", "label": "Spending budget set (Costs)", "ok": bool(db.scalar(select(func.count()).select_from(Budget).where(
            Budget.tenant_id == tid, Budget.scope == "global", Budget.kill_switch.is_(False))))},
        {"key": "test", "label": "Connection tested", "ok": bool(out["last_test"].get("ok"))},
    ]
    out["live_ready"] = all(c["ok"] for c in out["checks"][:4])
    out["price"] = {u: str(pr[u].paise_per_unit * 1_000_000 / 100) for u in ("input_token", "output_token") if u in pr}  # ₹ per million tokens
    return out


@router.get("/admin/ai")
def ai_settings(db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    return _ai_view(db, p.tenant_id)


class AiIn(BaseModel):
    mode: str | None = Field(default=None, pattern="^(off|fixture|live)$")
    gemini_model: str | None = Field(default=None, max_length=120, pattern=r"^[A-Za-z0-9._\-/]*$")
    gemini_key: str | None = Field(default=None, max_length=400)
    openai_model: str | None = Field(default=None, max_length=120, pattern=r"^[A-Za-z0-9._\-/]*$")
    openai_key: str | None = Field(default=None, max_length=400)
    clear: list[str] = Field(default_factory=list, max_length=2)  # "gemini" / "openai": forget the key saved on screen


@router.put("/admin/ai")
def save_ai(body: AiIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    row = db.scalar(select(AiSetting).where(AiSetting.tenant_id == p.tenant_id))
    if row is None:
        cur = aiconfig.get(db, p.tenant_id)
        row = AiSetting(tenant_id=p.tenant_id, mode=cur.mode, hints={}, last_test={})
        db.add(row)
    hints, changed = dict(row.hints or {}), []
    for prov in ("gemini", "openai"):
        key, model = getattr(body, f"{prov}_key"), getattr(body, f"{prov}_model")
        if prov in body.clear:
            setattr(row, f"{prov}_key", None)
            hints.pop(prov, None)
            changed.append(f"{prov}_key_cleared")
        if key and key.strip():
            setattr(row, f"{prov}_key", aiconfig.seal(key.strip()))
            hints[prov] = key.strip()[-4:]
            changed.append(f"{prov}_key")
        if model is not None:
            setattr(row, f"{prov}_model", model.strip() or None)
            changed.append(f"{prov}_model")
        if f"{prov}_key" in changed or f"{prov}_model" in changed:
            row.last_test = {}
    row.hints = hints
    db.flush()
    if body.mode:
        if body.mode == "live" and not _ai_view(db, p.tenant_id)["live_ready"]:
            missing = [c["label"] for c in _ai_view(db, p.tenant_id)["checks"][:4] if not c["ok"]]
            raise ApiError(409, "ai_not_ready", "Live AI needs: " + "; ".join(missing))
        row.mode = body.mode
        changed.append(f"mode={body.mode}")
    row.updated_by = p.id
    audit(db, request, p, "ai.settings_update", "ai_setting", row.id, changed=changed)  # never the key itself
    db.commit()
    return _ai_view(db, p.tenant_id)


class AiTestIn(BaseModel):
    provider: str = Field(default="gemini", pattern="^(gemini|openai)$")


@router.post("/admin/ai/test")
def test_ai(body: AiTestIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    result = aiconfig.test(aiconfig.get(db, p.tenant_id), body.provider)
    row = db.scalar(select(AiSetting).where(AiSetting.tenant_id == p.tenant_id))
    if row is None:
        cur = aiconfig.get(db, p.tenant_id)
        row = AiSetting(tenant_id=p.tenant_id, mode=cur.mode, hints={})
        db.add(row)
    row.last_test = {**result, "provider": body.provider, "at": date.today().isoformat()}
    audit(db, request, p, "ai.test", "ai_setting", "", provider=body.provider, ok=result["ok"])
    db.commit()
    return result


# ---------------------------------------------------------------- AI reading of the handout, and the meter
class MeterIn(BaseModel):
    template: str = Field(pattern="^(write|slides|mindmap|bank|doubts|intake)$")
    calls: int = Field(default=1, ge=1, le=2000)


@router.post("/admin/ai/estimate")
def ai_estimate(body: MeterIn, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Meter before any AI action: tokens and ₹ at the dated price; zero when AI is off or in sample mode."""
    return gateway.estimate(db, p.tenant_id, body.template, body.calls)


@router.get("/courses/{course_id}/ai-spend")
def ai_spend(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    return intake.spend(db, load_course(db, p, course_id).id)


@router.get("/versions/{version_id}/ai-read")
def ai_read_get(version_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    v = load_version(db, p, version_id)
    return {"estimate": intake.estimate(db, v), "proposal": (v.meta or {}).get("ai_proposal")}


@router.post("/versions/{version_id}/ai-read")
def ai_read(version_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator"))):
    v = load_version(db, p, version_id, write=True)
    try:
        prop = intake.read(db, v, p.id)
    except gateway.AiUnavailable as e:
        raise ApiError(503, "ai_unavailable", f"{e}. Turn AI on in Settings → AI setup, or map the course by hand.")
    except ValueError as e:
        raise ApiError(409, "ai_read_failed", str(e))
    audit(db, request, p, "ai.read_handout", "course_version", v.id, provider=prop["provider"], pages=prop["pages"], cost_paise=prop["cost_paise"])
    db.commit()
    return prop


@router.post("/versions/{version_id}/autopilot", status_code=202)
def autopilot_start(version_id: uuid.UUID, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db),
                    p: Principal = Depends(require("admin", "coordinator"))):
    """Run every course step automatically up to the final staff review. Safe to call again: finished parts are skipped."""
    v = load_version(db, p, version_id, write=True)
    if v.status != "draft":
        raise ApiError(409, "version_frozen", "Published releases are frozen. Work in a new draft version.")
    rec = (v.meta or {}).get("autopilot") or {}
    if autopilot.busy(rec) or (rec.get("state") == "waiting_for_ai" and not autopilot.ai_on(db, p.tenant_id)):
        return rec
    rec = autopilot.start(v, p.id)
    audit(db, request, p, "autopilot.start", "course_version", v.id)
    db.commit()
    tasks.add_task(autopilot.run, v.id, p.id)
    return rec


class ApplyIn(BaseModel):
    parts: list[str] = Field(min_length=1)


@router.post("/versions/{version_id}/ai-read/apply")
def ai_read_apply(version_id: uuid.UUID, body: ApplyIn, request: Request, db: Session = Depends(get_db),
                  p: Principal = Depends(require("admin", "coordinator"))):
    v = load_version(db, p, version_id, write=True)
    if bad := [x for x in body.parts if x not in intake.PARTS]:
        raise ApiError(422, "invalid_parts", f"Parts must be from {intake.PARTS}", {"bad": bad})
    try:
        done = intake.apply(db, v, body.parts)
    except ValueError as e:
        raise ApiError(409, "nothing_to_apply", str(e))
    audit(db, request, p, "ai.apply_reading", "course_version", v.id, **done)
    db.commit()
    return done


class GeminiPriceIn(BaseModel):
    input_rupees_per_million: Decimal = Field(gt=0, le=100000)
    output_rupees_per_million: Decimal = Field(gt=0, le=100000)
    source: str = Field(min_length=3, max_length=300)


@router.post("/admin/ai/price", status_code=201)
def ai_price(body: GeminiPriceIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    """Dated Gemini price for the chosen model, entered as ₹ per million tokens (stored as paise per token)."""
    c = aiconfig.get(db, p.tenant_id)
    if not c.gemini_model:
        raise ApiError(409, "no_model", "Choose the Gemini model first")
    for unit, rupees in (("input_token", body.input_rupees_per_million), ("output_token", body.output_rupees_per_million)):
        db.add(ProviderPrice(tenant_id=p.tenant_id, provider="gemini", model=c.gemini_model, unit=unit, paise_per_unit=rupees * 100 / 1_000_000,
                             effective_from=date.today(), fx_basis="entered in rupees on the AI setup screen", source=body.source))
    audit(db, request, p, "price.add", "provider_price", "", provider="gemini", model=c.gemini_model,
          input_rupees_per_million=str(body.input_rupees_per_million), output_rupees_per_million=str(body.output_rupees_per_million))
    db.commit()
    return {"model": c.gemini_model}
