"""Server-side scoring. Answer keys never leave the server; models never award marks."""
import hashlib
import re

from app import bank, runner, verify

def auto_types() -> tuple[str, ...]:
    """Auto-scored types available now: coding needs an isolated runner."""
    return AUTO if runner.available() else tuple(t for t in AUTO if t != "coding")


AUTO = ("mcq", "multi", "numeric", "coding")  # deterministic types usable for diagnostics


def pick_params(item, seed: str) -> dict | None:
    params = (item.scoring or {}).get("params")
    if not params:
        return None
    options = bank.combos(params, limit=200)
    return options[int(hashlib.sha256(f"{seed}:{item.id}".encode()).hexdigest(), 16) % len(options)]


def present(item, params: dict | None) -> dict:
    """Learner view of an item, with parameters filled in."""
    view = bank.learner_view(item)
    if params:
        view["stem"] = {**view["stem"], "text": view["stem"]["text"].format(**params)}
    return view


def _num(x) -> float | None:
    try:
        return float(str(x).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def score(item, answer: dict, params: dict | None = None) -> dict:
    """Return {correct: True|False|None, tag}. None means a person must mark it."""
    sc = item.scoring or {}
    value = answer.get("value")
    if item.type in ("mcq", "multi"):
        chosen = sorted(int(v) for v in (value if isinstance(value, list) else [value]) if str(v).lstrip("-").isdigit())
        ok = chosen == sorted(sc.get("key") or [])
        tag = None if ok else next((sc.get("distractor_tags", {}).get(str(c)) for c in chosen if str(c) in sc.get("distractor_tags", {})), None)
        return {"correct": ok, "tag": tag}
    if item.type == "numeric":
        got = _num(value)
        if got is None:
            return {"correct": False, "tag": "not_a_number"}
        want = verify.arith(sc["params"]["formula"], params) if params else float(sc["answer"])
        tol = float(sc.get("tolerance") or 0) or (0.05 if params else 0)
        ok = abs(got - want) <= tol + 1e-9
        near = [t for v, t in (sc.get("distractor_values") or {}).items() if _num(v) is not None and abs(_num(v) - got) <= tol + 1e-9]
        tag = None if ok else next(iter(near), None)
        return {"correct": ok, "tag": tag}
    if item.type == "coding" and sc.get("expected_query"):
        try:  # both run in the isolated runner; the API never executes learner SQL
            got = runner.sql(sc["setup_sql"], str(value or ""))
            want = {"rows": verify.sql(sc["setup_sql"], sc["expected_query"])}  # staff-verified reference, not a submission
        except runner.RunnerUnavailable:
            return {"correct": None, "tag": "runner_unavailable"}
        if not got["ok"]:
            return {"correct": False, "tag": "timeout" if got.get("code") == "timeout" else "query_error"}
        norm = lambda rows: sorted(tuple(str(c) for c in r) for r in rows)  # noqa: E731
        g, w = norm(got["rows"]), norm(want["rows"])
        return {"correct": g == w, "tag": None if g == w else ("row_count" if len(g) != len(w) else "values")}
    if item.type == "short" and sc.get("accept"):
        text = str(value or "").casefold()
        if all(re.search(rf"\b{re.escape(w.casefold())}", text) for w in sc["accept"]):
            return {"correct": True, "tag": None}
    return {"correct": None, "tag": None}
