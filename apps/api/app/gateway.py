"""Server-only model gateway. Domain logic never depends on it: with AI off every caller has a non-AI path.

Modes: off (no calls, raises AiUnavailable), fixture (deterministic local output, zero network),
live (Gemini primary, optional OpenAI reviewer) — only with keys, model ids, dated prices and a budget.
"""
import html
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import budget
from app.config import settings
from app.models import ModelUsage, ProviderPrice
from app.prompts import SYSTEM_RULES, SYSTEM_RULES_VERSION, TEMPLATES


class AiUnavailable(Exception):
    pass


@dataclass
class GenResult:
    status: str  # ok | needs_review
    data: dict | None
    issues: list[str] = field(default_factory=list)
    usage_id: str | None = None
    provider: str = ""
    model: str = ""


def build_prompt(template: str, inputs: dict, spans: list[dict]) -> tuple[str, str]:
    t = TEMPLATES[template]
    docs = "\n".join(f'<document id="{html.escape(str(s["id"]))}">{html.escape(str(s["text"]))[:20000]}</document>' for s in spans)
    schema = json.dumps(t["schema"].model_json_schema())[:8000]
    user = (f"TASK ({template} {t['version']}): {t['task']}\nINPUTS: {json.dumps(inputs, ensure_ascii=False)[:8000]}\n"
            f"ALLOWED_CITATION_IDS: {json.dumps([s['id'] for s in spans])}\nSCHEMA: {schema}\nEVIDENCE:\n{docs}")
    return SYSTEM_RULES, user


def validate(template: str, raw: str, span_ids: set[str]) -> tuple[dict | None, list[str]]:
    try:
        data = json.loads(raw)
        obj = TEMPLATES[template]["schema"].model_validate(data)
    except (json.JSONDecodeError, ValidationError) as e:
        return None, [f"malformed: {str(e)[:300]}"]
    cited: set[str] = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("citations", "citationIds") and isinstance(v, list):
                    cited.update(map(str, v))
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj.model_dump())
    unknown = sorted(cited - span_ids)
    issues = [f"unknown citation ids: {', '.join(unknown)}"] if unknown else []
    return obj.model_dump(), issues


# ---------------------------------------------------------------- fixture mode (deterministic, no network)
def _fixture(template: str, inputs: dict, spans: list[dict]) -> str:
    if inputs.get("_fixture") == "malformed":
        return '{"sections": [ {"name": "what", "text": '
    ids = [s["id"] for s in spans]
    first = spans[0]["text"][:400] if spans else ""
    node = inputs.get("node_name", inputs.get("node", "this concept"))
    if template == "write":
        names = ["what", "why", "use", "prior_skill", "target", "analogy", "example", "common_error", "transfer", "worked_key", "recap"]
        secs = [{"name": n, "text": f"[{n}] {node}: {first}" if spans else f"[{n}] {node}: no approved source span supplied.",
                 "citations": ids[:1], "illustrative": n in ("example", "transfer")} for n in names]
        return json.dumps({"sections": secs, "missing_support": [] if spans else ["no approved spans"]})
    if template == "slides":
        return json.dumps({"slides": [{"title": f"{node}: objectives", "layoutId": "objectives", "blocks": [first[:160] or str(node)],
                                       "speakerNotes": "Read the objective aloud.", "visualSpec": {}, "altText": "Objectives list",
                                       "citationIds": ids[:1], "checkId": None}]})
    if template == "doubts":
        return json.dumps({"answer": first[:600] if spans else "I could not find this in the approved material.",
                           "worked_example": "", "check_question": "", "citations": ids[:2], "supported": bool(spans),
                           "gaps": [] if spans else ["no authorised passage covers this question"]})
    if template == "review":
        return json.dumps({"issues": []})
    if template == "alternatives":
        return json.dumps({"method": inputs.get("method", "worked table"), "duration_min": 5, "context": str(node), "inputs": [],
                           "steps": ["Read the source passage", "Fill the table"], "hints": [], "expected_output": "",
                           "explanation": first[:300], "new_practice": "", "citations": ids[:1]})
    if template == "feedback":
        return json.dumps({"criteria": [], "missing_steps": [], "coaching_question": "Which step would you check first?"})
    if template == "bank":
        kid = (inputs.get("cell") or {}).get("knowledge_id") or str(node)
        return json.dumps({"items": [{"type": "mcq", "stem": f"[fixture draft] Which statement about {kid} matches the approved notes?", "knowledge_ids": [kid],
                                      "bloom_rationale": "recall", "difficulty": 1, "solution": "Option A restates the approved definition.",
                                      "rubric": [], "options": ["Restates the approved definition", "Contradicts the notes", "Unrelated claim"],
                                      "key": [0], "distractor_reasons": ["contradiction", "irrelevant"], "misconception_ids": [], "citations": ids[:1]}]})
    if template == "map":
        return json.dumps({"nodes": [], "edges": [], "pending": ["fixture mode: staff must map"], "citations": ids[:1]})
    return json.dumps({"course": {}, "prerequisites": [], "outline": [], "contradictions": []})


# ---------------------------------------------------------------- live adapters
_last_call: dict[str, list[float]] = {}


def _rate_ok(provider: str, rpm: int = 30) -> None:
    # ponytail: per-process ceiling; use a shared Redis limiter when running several workers.
    now = time.monotonic()
    calls = [t for t in _last_call.get(provider, []) if now - t < 60]
    if len(calls) >= rpm:
        raise AiUnavailable("rate ceiling reached; retry later")
    _last_call[provider] = [*calls, now]


def _gemini(system: str, user: str, max_output: int) -> tuple[str, dict, str]:
    key, model = settings.gemini_api_key, settings.gemini_model
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                   headers={"x-goog-api-key": key.get_secret_value()}, timeout=settings.model_timeout_s,
                   json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                         "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": max_output, "temperature": 0.2}})
    r.raise_for_status()
    j = r.json()
    text = j["candidates"][0]["content"]["parts"][0]["text"]
    u = j.get("usageMetadata", {})
    usage = {"input": u.get("promptTokenCount", 0) - u.get("cachedContentTokenCount", 0),
             "cached": u.get("cachedContentTokenCount", 0), "output": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)}
    return text, usage, j.get("responseId") or f"gemini-{uuid.uuid4()}"


def _openai(system: str, user: str, max_output: int) -> tuple[str, dict, str]:
    r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=settings.model_timeout_s,
                   headers={"authorization": f"Bearer {settings.openai_api_key.get_secret_value()}"},
                   json={"model": settings.openai_model, "max_completion_tokens": max_output, "response_format": {"type": "json_object"},
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    r.raise_for_status()
    j = r.json()
    u = j.get("usage", {})
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    return j["choices"][0]["message"]["content"], {"input": u.get("prompt_tokens", 0) - cached, "cached": cached,
                                                   "output": u.get("completion_tokens", 0)}, j.get("id") or f"openai-{uuid.uuid4()}"


def prices(db: Session, tenant_id, provider: str, model: str) -> dict[str, ProviderPrice]:
    rows = db.scalars(select(ProviderPrice).where(ProviderPrice.tenant_id == tenant_id, ProviderPrice.provider == provider,
                                                  ProviderPrice.model == model, ProviderPrice.effective_from <= date.today())
                      .order_by(ProviderPrice.effective_from))
    out: dict[str, ProviderPrice] = {}
    for r in rows:
        out[r.unit] = r  # latest effective rate wins
    return out


def cost(p: dict[str, ProviderPrice], usage: dict) -> Decimal:
    return (Decimal(usage.get("input", 0)) * p["input_token"].paise_per_unit
            + Decimal(usage.get("cached", 0)) * p.get("cached_input_token", p["input_token"]).paise_per_unit
            + Decimal(usage.get("output", 0)) * p["output_token"].paise_per_unit)


def live_status() -> dict:
    return {"mode": settings.ai_mode,
            "gemini": "configured" if settings.gemini_api_key and settings.gemini_model else "not configured",
            "openai_reviewer": "configured" if settings.openai_api_key and settings.openai_model else "not configured"}


def generate(db: Session, *, tenant_id, template: str, inputs: dict, spans: list[dict], purpose: str, course_id=None,
             job_id=None, idempotency_key: str | None = None, reviewer: bool = False, user_id=None) -> GenResult:
    if settings.ai_mode == "off":
        raise AiUnavailable("AI services are turned off")
    if template not in TEMPLATES:
        raise ValueError("unknown template")
    t = TEMPLATES[template]
    system, user = build_prompt(template, inputs, spans)
    span_ids = {str(s["id"]) for s in spans}
    started = time.monotonic()
    if settings.ai_mode == "fixture":
        raw, usage, req_id, provider, model, cost_paise, res = _fixture(template, inputs, spans), {}, f"fixture-{uuid.uuid4()}", \
            "fixture", "fixture", Decimal(0), None
    else:
        provider = "openai" if reviewer else "gemini"
        model = settings.openai_model if reviewer else settings.gemini_model
        if not model or not (settings.openai_api_key if reviewer else settings.gemini_api_key):
            raise AiUnavailable(f"{provider} is not configured")
        p = prices(db, tenant_id, provider, model)
        if "input_token" not in p or "output_token" not in p:
            raise AiUnavailable(f"No dated price configured for {provider}/{model}; refusing paid call")
        upper = cost(p, {"input": len(system + user) // 2 + 50, "output": t["max_output"]})
        try:
            res = budget.reserve(db, tenant_id, upper, idempotency_key or f"gen:{uuid.uuid4()}", purpose, course_id, job_id, provider, user_id)
        except budget.BudgetError as e:
            raise AiUnavailable(str(e))
        if res.status == "settled":
            raise AiUnavailable("This request was already completed and billed; reuse the persisted result")
        if res.status == "unknown":
            budget.reconcile_unknown(db, res, None)
            raise AiUnavailable("Previous attempt had an unknown outcome; it was reconciled at the reserved amount")
        db.commit()  # reservation is durable before the network call
        _rate_ok(provider)
        call = _openai if reviewer else _gemini
        raw = None
        for attempt in range(settings.model_max_retries + 1):
            try:
                raw, usage, req_id = call(system, user, t["max_output"])
                break
            except httpx.TimeoutException:
                budget.mark_unknown(res)
                db.add(ModelUsage(tenant_id=tenant_id, provider=provider, model=model, provider_request_id=f"unknown-{res.id}",
                                  template=template, template_version=t["version"], purpose=purpose, course_id=course_id,
                                  job_id=job_id, reservation_id=res.id, user_id=user_id, outcome="unknown"))
                db.commit()
                raise AiUnavailable("Model call timed out; outcome unknown and will be reconciled before retry")
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429, 500, 502, 503) and attempt < settings.model_max_retries:
                    time.sleep(min(2 ** attempt, 8))
                    continue
                budget.release(res)
                db.commit()
                raise AiUnavailable(f"{provider} returned {e.response.status_code}")
            except httpx.HTTPError:
                budget.release(res)
                db.commit()
                raise AiUnavailable(f"{provider} unreachable")
        cost_paise = cost(p, usage)
        budget.settle(res, cost_paise)
    data, issues = validate(template, raw, span_ids)
    u = ModelUsage(tenant_id=tenant_id, provider=provider, model=model, provider_request_id=req_id, template=template,
                   template_version=f"{t['version']}/{SYSTEM_RULES_VERSION}", purpose=purpose, course_id=course_id, job_id=job_id,
                   reservation_id=res.id if res else None, user_id=user_id, input_tokens=usage.get("input", 0),
                   cached_input_tokens=usage.get("cached", 0), output_tokens=usage.get("output", 0), cost_paise=cost_paise,
                   outcome="ok" if data is not None else "malformed", latency_ms=int((time.monotonic() - started) * 1000))
    db.add(u)
    db.flush()
    return GenResult(status="ok" if data is not None and not issues else "needs_review", data=data, issues=issues,
                     usage_id=str(u.id), provider=provider, model=model)
