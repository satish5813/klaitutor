"""Step 13: item, rubric and blueprint validation; parametric variants. Pure functions over dicts."""
import itertools
import re

from app import verify

TYPES = ("mcq", "multi", "short", "numeric", "coding", "case", "assignment", "oral")
RUBRIC_TYPES = ("case", "assignment", "oral")
STEM_FIELDS = {"text", "options", "schema", "language", "data", "table", "media", "translations"}
DIMENSIONS = ("conceptual", "application", "higher_reasoning", "explanation")


def _norm(s) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().casefold()


def validate_item(it: dict, rubric_ids: set[str], disabled_types: set[str] = frozenset()) -> list[dict]:
    """Return a list of {code, message}. Empty list = valid."""
    p: list[dict] = []

    def bad(code, msg):
        p.append({"code": code, "message": msg})

    typ, stem, sc = it.get("type"), it.get("stem") or {}, it.get("scoring") or {}
    if typ not in TYPES:
        bad("invalid_type", f"type must be one of {TYPES}")
        return p
    if typ in disabled_types:
        bad("type_disabled", f"{typ} items are disabled for this course")
    if not str(stem.get("text", "")).strip():
        bad("missing_stem", "the question text is empty")
    if not it.get("knowledge_ids"):
        bad("missing_knowledge", "link at least one knowledge id")
    if not 1 <= int(it.get("btl") or 0) <= 6:
        bad("invalid_btl", "BTL must be 1–6")
    if not 1 <= int(it.get("difficulty") or 0) <= 5:
        bad("invalid_difficulty", "difficulty must be 1–5")
    if float(it.get("marks") or 0) <= 0:
        bad("impossible_total", "marks must be positive")
    if it.get("dimension", "application") not in DIMENSIONS:
        bad("invalid_dimension", f"dimension must be one of {DIMENSIONS}")
    if it.get("mode", "both") not in ("practice", "controlled", "both"):
        bad("invalid_mode", "mode must be practice, controlled or both")
    if extra := set(stem) - STEM_FIELDS:
        bad("leaked_answer", f"student stem carries non-stem fields: {sorted(extra)}")
    if any(not str((m or {}).get("src", "")).startswith("data:image/") for m in stem.get("media") or []):
        bad("unsafe_media", "question pictures must be embedded images (data:image/...)")
    opts = stem.get("options")
    if typ in ("mcq", "multi"):
        if not isinstance(opts, list) or len(opts) < 2:
            bad("missing_options", "at least two options")
            opts = []
        if len({_norm(o) for o in opts}) != len(opts):
            bad("duplicate_options", "two options read the same")
        key = sc.get("key")
        ok_shape = isinstance(key, list) and key and all(isinstance(k, int) and 0 <= k < len(opts) for k in key) and len(set(key)) == len(key)
        if not ok_shape or (typ == "mcq" and len(key) != 1) or (typ == "multi" and len(key) >= len(opts)):
            bad("invalid_key", "key must index existing options (exactly one for MCQ; not all options for multi-select)")
        for k in (sc.get("distractor_tags") or {}):
            if not str(k).isdigit() or int(k) >= len(opts) or (isinstance(key, list) and int(k) in key):
                bad("invalid_distractor_tag", f"distractor tag on option {k} is not a wrong option")
    if typ == "numeric":
        if sc.get("params"):
            p += [{"code": "invalid_variant", "message": m} for m in _param_problems(sc["params"], stem.get("text", ""))]
        elif not isinstance(sc.get("answer"), int | float):
            bad("invalid_key", "numeric answer missing")
        if float(sc.get("tolerance") or 0) < 0:
            bad("invalid_key", "tolerance cannot be negative")
    if typ == "short" and not (sc.get("accept") or it.get("rubric_id")):
        bad("invalid_key", "short answers need accepted keywords or a rubric")
    if typ == "coding":
        if not (sc.get("setup_sql") and sc.get("expected_query")):
            bad("invalid_key", "coding items need a fixture and a reference solution")
        else:
            try:
                verify.sql(sc["setup_sql"], sc["expected_query"])
            except Exception as e:
                bad("invalid_key", f"reference solution does not run: {str(e)[:120]}")
    if typ in RUBRIC_TYPES or (typ == "short" and it.get("rubric_id")):
        if not it.get("rubric_id"):
            bad("missing_rubric", f"{typ} items need a rubric")
        elif it["rubric_id"] not in rubric_ids:
            bad("missing_rubric", f"rubric {it['rubric_id']} does not exist")
    # leaks: anything from the scoring payload visible to the learner
    visible = _norm(" ".join([str(stem.get("text", "")), *map(str, opts or []), *map(str, it.get("hints") or [])]))
    for secret in (sc.get("solution"), sc.get("expected_query")):
        if secret and len(_norm(secret)) >= 12 and _norm(secret) in visible:
            bad("leaked_answer", "the worked solution appears in the stem, options or hints")
            break
    # "Answer: B" leaks; "rows for a key = …" is prose
    if re.search(r"(?<![a-z] )\b(answer|ans|key)\s*[:=]", visible) or re.search(r"\(\s*correct\s*\)", visible):
        bad("leaked_answer", "the stem or options label the answer")
    return p


def _param_problems(params: dict, text: str) -> list[str]:
    names = [k for k in params if k != "formula"]
    if "formula" not in params or not names:
        return ["parametric items need values and a formula"]
    missing = [n for n in names if "{" + n + "}" not in text]
    if missing:
        return [f"stem does not show parameter(s) {missing}"]
    out = []
    for combo in combos(params, limit=50):
        try:
            v = verify.arith(params["formula"], combo)
            if v != v or abs(v) == float("inf"):
                out.append(f"formula is undefined for {combo}")
        except Exception as e:
            out.append(f"formula fails for {combo}: {str(e)[:80]}")
    return out


def combos(params: dict, limit: int = 100) -> list[dict]:
    names = [k for k in params if k != "formula"]
    return [dict(zip(names, vals, strict=True)) for vals in itertools.islice(itertools.product(*(params[n] for n in names)), limit)]


def variants(it: dict, count: int) -> list[dict]:
    """Concrete numeric variants of a parametric item; each answer is computed, then re-validated by the caller."""
    sc = it["scoring"]
    out, seen = [], set()
    for combo in combos(sc["params"], limit=500):
        text = it["stem"]["text"].format(**combo)
        if text in seen:
            continue
        seen.add(text)
        ans = round(verify.arith(sc["params"]["formula"], combo), 4)
        out.append({**it, "stem": {**it["stem"], "text": text},
                    "scoring": {k: v for k, v in sc.items() if k != "params"} | {"answer": ans, "solution": f"{sc['params']['formula']} with {combo} = {ans}"}})
        if len(out) >= count:
            break
    return out


def check_blueprint(bp: dict, items: list[dict], weights: dict | None = None) -> list[dict]:
    """Feasibility: totals add up, enough eligible items per cell, practice/controlled split respected, time fits."""
    p = []
    cells = bp.get("cells") or []
    if not cells:
        p.append({"code": "empty_blueprint", "message": "add at least one cell"})
    marks = sum(float(c.get("marks", c.get("count", 0))) for c in cells)
    if bp.get("total_marks") and abs(marks - float(bp["total_marks"])) > 1e-9:
        p.append({"code": "impossible_total", "message": f"cells add to {marks:g} marks but the total is {bp['total_marks']:g}"})
    allowed = ("controlled", "both") if bp.get("controlled") else ("practice", "both")
    pool_time = 0
    for c in cells:
        pool = [i for i in items if c.get("knowledge_id") in i["knowledge_ids"] and i.get("mode", "both") in allowed and i.get("status") == "approved"
                and (not c.get("type") or i["type"] == c["type"]) and (not c.get("btl") or i["btl"] == c["btl"])]
        need = int(c.get("count", 0))
        if need <= 0:
            p.append({"code": "impossible_total", "message": f"cell {c.get('knowledge_id')} asks for {need} items"})
        if len(pool) < need:
            p.append({"code": "insufficient_items", "message": f"{c.get('knowledge_id')}: needs {need}, {len(pool)} approved {'/'.join(allowed)} items"})
        pool_time += sum(sorted(i.get("duration_s", 90) for i in pool)[:need])
    if bp.get("duration_min") and pool_time > bp["duration_min"] * 60:
        p.append({"code": "impossible_total", "message": f"shortest selection needs {pool_time // 60} min but only {bp['duration_min']} min allowed"})
    if bp.get("controlled") and not bp.get("max_attempts"):
        p.append({"code": "unbounded_controlled", "message": "controlled tests need a maximum number of attempts"})
    return p


def check_weights(w: dict) -> list[dict]:
    p = []
    if any(k not in TYPES for k in w):
        p.append({"code": "invalid_weight", "message": f"weights must use item types {TYPES}"})
    if any((not isinstance(v, int | float)) or v < 0 for v in w.values()):
        p.append({"code": "invalid_weight", "message": "weights must be non-negative numbers"})
    elif abs(sum(w.values()) - 100) > 1e-9:
        p.append({"code": "weights_not_100", "message": f"weights add to {sum(w.values()):g}, not 100"})
    return p


def learner_view(it) -> dict:
    """What a learner may see. Scoring, rubric internals and source never leave the server."""
    return {"id": str(it.id), "external_id": it.external_id, "revision": it.revision, "type": it.type, "stem": it.stem, "marks": it.marks,
            "duration_s": it.duration_s, "knowledge_ids": it.knowledge_ids}
