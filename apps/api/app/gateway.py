"""Server-only model gateway. Domain logic never depends on it: with AI off every caller has a non-AI path.

Modes: off (no calls, raises AiUnavailable), fixture (deterministic local output, zero network),
live (Gemini primary, optional OpenAI reviewer) — only with keys, model ids, dated prices and a budget.
"""
import html
import itertools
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

from app import aiconfig, budget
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
        return json.dumps({"sections": secs, "missing_support": [] if spans else ["no approved spans"],
                           "key_terms": [{"term": str(node), "meaning": "[sample] the idea this lesson teaches"}],
                           "tables": [{"title": "[sample] at a glance", "columns": ["Step", "What to do"], "rows": [["1", "Read"], ["2", "Apply"]]}],
                           "diagrams": [{"kind": "flow", "title": "[sample] how it works",
                                         "nodes": [{"label": "Read the case"}, {"label": "Apply the idea"}, {"label": "Check the result"}]}]})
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
    if template == "mindmap":
        return json.dumps({"central": str(node), "branches": [{"label": lab, "points": [f"[sample] {lab.lower()} of {node}"], "citations": ids[:1]}
                                                              for lab in ("What it is", "Why it matters", "How to use it", "Common mistake")]})
    if template == "intake":
        topics = inputs.get("existing_topics") or []
        cos = inputs.get("existing_outcomes") or []
        return json.dumps({
            "outcomes": [{"code": o["code"], "text": o.get("text") or "", "btl": o.get("btl"), "citations": ids[:1]} for o in cos],
            "programme_outcomes": [], "co_po": [],
            "topics": [{"id": t["id"], "name": t["name"], "module": t.get("module"), "co": t.get("co") or (cos[0]["code"] if cos else None),
                        "btl": t.get("btl") or 2, "citations": ids[:1]} for t in topics],
            "prerequisites": [{"before": a["id"], "after": b["id"], "reason": "[sample] listed earlier in the outline", "citations": ids[:1]}
                              for a, b in itertools.pairwise(topics[:4])],
            "prerequisite_courses": [{"name": "[sample] Foundations", "code": None, "concepts": ["[sample] basic term 1", "[sample] basic term 2"],
                                      "needed_by": [t["id"] for t in topics[:1]], "reason": "[sample] not read by AI", "citations": ids[:1]}],
            "gaps": ["Sample drafts mode: these proposals were not read by AI."]})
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


def _timeout(max_output: int) -> float:
    """Long answers take longer: allow about 40 output tokens a second (a 16,000-token handout reading gets 400 s)."""
    return max(settings.model_timeout_s, max_output / 40)


def _gemini(key: str, model: str, system: str, user: str, max_output: int) -> tuple[str, dict, str]:
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                   headers={"x-goog-api-key": key}, timeout=_timeout(max_output),
                   json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                         "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": max_output, "temperature": 0.2}})
    r.raise_for_status()
    j = r.json()
    text = j["candidates"][0]["content"]["parts"][0]["text"]
    u = j.get("usageMetadata", {})
    usage = {"input": u.get("promptTokenCount", 0) - u.get("cachedContentTokenCount", 0),
             "cached": u.get("cachedContentTokenCount", 0), "output": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)}
    return text, usage, j.get("responseId") or f"gemini-{uuid.uuid4()}"


def _openai(key: str, model: str, system: str, user: str, max_output: int) -> tuple[str, dict, str]:
    r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=_timeout(max_output),
                   headers={"authorization": f"Bearer {key}"},
                   json={"model": model, "max_completion_tokens": max_output, "response_format": {"type": "json_object"},
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    r.raise_for_status()
    j = r.json()
    u = j.get("usage", {})
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    return j["choices"][0]["message"]["content"], {"input": u.get("prompt_tokens", 0) - cached, "cached": cached,
                                                   "output": u.get("completion_tokens", 0)}, j.get("id") or f"openai-{uuid.uuid4()}"


LOCAL_OK = ("doubts", "mistakes", "translate", "topic_view")  # what a small local model may draft; the answer still needs citations that exist in the evidence


def _local(model: str, system: str, user: str, max_output: int, schema: dict, temperature: float = 0.1) -> tuple[str, dict, str]:
    """Ollama on this machine. The answer must fit the template schema; nothing is billed and nothing leaves the server."""
    r = httpx.post(f"{settings.local_llm_url}/api/chat", timeout=max(settings.model_timeout_s, 120),
                   json={"model": model, "stream": False, "format": schema, "options": {"temperature": temperature, "num_predict": max_output},
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    r.raise_for_status()
    j = r.json()
    return j["message"]["content"], {"input": j.get("prompt_eval_count", 0), "output": j.get("eval_count", 0)}, f"local-{uuid.uuid4()}"


def rate(db: Session, usage_id, confidence: float, declined: bool) -> None:
    """Record how well a small-model answer was backed by the notes, and whether it was dropped. Only a number about the answer; no learner text."""
    u = db.get(ModelUsage, usage_id)
    if u is not None:
        u.confidence = round(confidence, 3)
        if declined:
            u.outcome = "declined"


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


EST_TOKENS = {"write": (3000, 8000), "slides": (4000, 6000), "mindmap": (2500, 2500), "bank": (3000, 5000), "doubts": (2500, 1200),
              "intake": (0, 10000)}  # (input, output) planning estimates per call; intake input is counted from the pages


def estimate(db: Session, tenant_id, template: str, calls: int = 1, input_tokens: int | None = None) -> dict:
    """The meter before a run: tokens and rupees (paise) for `calls` calls of `template` at the dated price.
    Off and Sample drafts cost nothing. Without a dated price the cost is unknown and a live call would be refused."""
    i, o = EST_TOKENS.get(template, (3000, 3000))
    tokens = {"input": input_tokens if input_tokens is not None else i * calls, "output": o * calls}
    c = aiconfig.get(db, tenant_id)
    out = {"template": template, "calls": calls, "tokens": tokens, "ai_mode": c.mode, "cost_paise": "0", "note": ""}
    if c.mode == "off":
        out["note"] = "AI is off: no model call, no cost."
    elif c.mode == "fixture":
        out["note"] = "Sample drafts: no AI, no network, no cost."
    else:
        p = prices(db, tenant_id, "gemini", c.gemini_model or "")
        if "input_token" in p and "output_token" in p:
            out["cost_paise"] = str(cost(p, tokens).quantize(Decimal("0.0001")))
        else:
            out["cost_paise"], out["note"] = None, "No dated Gemini price: set it in Settings → AI setup. Live calls are refused until then."
    return out


def live_status(db: Session, tenant_id) -> dict:
    c = aiconfig.get(db, tenant_id)
    return {"mode": c.mode,
            "gemini": "configured" if c.gemini_key and c.gemini_model else "not configured",
            "openai_reviewer": "configured" if c.openai_key and c.openai_model else "not configured"}


def generate(db: Session, *, tenant_id, template: str, inputs: dict, spans: list[dict], purpose: str, course_id=None,
             job_id=None, idempotency_key: str | None = None, reviewer: bool = False, user_id=None, temperature: float | None = None) -> GenResult:
    c = aiconfig.get(db, tenant_id)
    if c.mode == "off":
        raise AiUnavailable("AI services are turned off")
    if template not in TEMPLATES:
        raise ValueError("unknown template")
    t = TEMPLATES[template]
    system, user = build_prompt(template, inputs, spans)
    span_ids = {str(s["id"]) for s in spans}
    started = time.monotonic()
    local = settings.local_llm_model if c.mode == "live" and template in LOCAL_OK and not reviewer else None
    if local:
        provider, model, res, cost_paise = "local", local, None, Decimal(0)
        try:
            more = () if temperature is None else (temperature,)  # a retry asks a little less deterministically
            raw, usage, req_id = _local(local, system, user, t["max_output"], t["schema"].model_json_schema(), *more)
        except httpx.HTTPError:
            raise AiUnavailable("The local model is not reachable")
    elif c.mode == "fixture":
        raw, usage, req_id, provider, model, cost_paise, res = _fixture(template, inputs, spans), {}, f"fixture-{uuid.uuid4()}", \
            "fixture", "fixture", Decimal(0), None
    else:
        provider = "openai" if reviewer else "gemini"
        model, key = (c.openai_model, c.openai_key) if reviewer else (c.gemini_model, c.gemini_key)
        if not model or not key:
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
                raw, usage, req_id = call(key, model, system, user, t["max_output"])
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
