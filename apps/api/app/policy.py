"""Deterministic tutoring policy (RULES.md). Pure: same input → same output, no I/O, no model calls.

`decide(inp)` takes a JSON-serialisable snapshot (ids only, no names) and returns the decision. Snapshots are stored so
any decision can be replayed against the policy version that made it."""
from datetime import datetime, timedelta

VERSION = "rules-v2"  # v2: a failed spaced recall reopens the concept for support
DIMS = ("conceptual", "application", "higher_reasoning", "independence", "retention", "explanation")
DEFAULT = {
    "weights": {"conceptual": 25, "application": 25, "higher_reasoning": 15, "independence": 15, "retention": 10, "explanation": 10},
    "applicable": list(DIMS), "critical": ["application"], "threshold": 85, "critical_min": 75, "unaided_successes": 2,
    "require_transfer": True, "retention_after_days": 3, "review_days": [3, 7, 21], "stale_days": 90,
}
CONCRETE = {"M-JOIN-FANOUT": "row_simulation", "M-DENOM": "count_table", "M-RATE-RAW": "count_table", "recall": "flashcards", "reasoning": "viva"}
GENERIC = ["row_simulation", "count_table", "trace", "flashcards", "case", "story", "mindmap", "whiteboard", "roleplay", "application_sim", "printable"]


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s)


def config(overrides: dict | None) -> dict:
    c = {**DEFAULT, **(overrides or {})}
    c["weights"] = {**DEFAULT["weights"], **((overrides or {}).get("weights") or {})}
    return c


def mastery(ev: list[dict], target_btl: int, cfg: dict) -> dict:
    """Coaching evidence for one concept. Each item counts once (its latest scored response). None = not observed."""
    latest: dict[str, dict] = {}
    for e in sorted(ev, key=lambda e: e["at"]):
        if e["correct"] is not None:
            latest[e["item"]] = e
    scored = list(latest.values())
    if not scored:
        return {"status": "unknown", "score": None, "coverage": 0, "dims": dict.fromkeys(DIMS), "unaided": 0, "transfer": False, "retained": False}
    dims: dict[str, float | None] = {}
    for d in ("conceptual", "application", "higher_reasoning", "explanation"):
        xs = [e for e in scored if e["dimension"] == d]
        dims[d] = round(100 * sum(e["correct"] for e in xs) / len(xs), 2) if xs else None
    dims["independence"] = round(100 * sum(e["correct"] and not e["hinted"] for e in scored) / len(scored), 2)
    first_ok = min((_t(e["at"]) for e in ev if e["correct"] and not e["hinted"]), default=None)
    later = [e for e in ev if e["correct"] is not None and first_ok and _t(e["at"]) - first_ok >= timedelta(days=cfg["retention_after_days"])]
    dims["retention"] = round(100 * sum(e["correct"] for e in later) / len(later), 2) if later else None
    app = [d for d in cfg["applicable"] if d in DIMS]
    present = [d for d in app if dims.get(d) is not None]
    w = cfg["weights"]
    total = sum(w[d] for d in present)
    score = round(sum(w[d] * dims[d] for d in present) / total, 2) if total else None
    coverage = round(100 * total / sum(w[d] for d in app), 2) if app else 0
    unaided = [e for e in scored if e["correct"] and not e["hinted"] and e["btl"] >= target_btl]
    contexts = {e["context"] for e in unaided}
    transfer = any(e["transfer"] for e in unaided) or len(contexts) > 1
    missing = [d for d in app if dims.get(d) is None and d != "retention"]
    crit_ok = all(dims.get(d) is not None and dims[d] >= cfg["critical_min"] for d in cfg["critical"] if d in app)
    ok = (score is not None and score >= cfg["threshold"] and not missing and crit_ok and len(unaided) >= cfg["unaided_successes"]
          and (transfer or not cfg["require_transfer"]))
    retained = ok and dims["retention"] is not None and dims["retention"] >= cfg["threshold"]
    weak = score is not None and score < 50 and len(scored) >= 2
    status = "verified" if ok else "support" if weak else "developing" if any(e["correct"] for e in scored) else "learning"
    return {"status": status, "score": score, "coverage": coverage, "dims": dims, "unaided": len(unaided), "transfer": transfer, "retained": retained,
            "missing": missing, "critical_ok": crit_ok}


def _method(inp: dict) -> str | None:
    """Concrete method for the error pattern, then what helped this learner before, then a generic order. Never the
    last method used or one the learner said did not help; None when nothing validated is left (no loop)."""
    avoid = {inp.get("last_method"), *(inp.get("unhelpful_methods") or [])}
    avail = [m for m in inp["methods"] if m not in avoid]
    for tag in inp.get("recent_tags") or []:
        for m in [CONCRETE.get(tag), *(inp.get("tag_methods", {}).get(tag) or [])]:
            if m in avail:
                return m
    for m in inp.get("helped_methods") or []:
        if m in avail:
            return m
    return next((m for m in GENERIC if m in avail), avail[0] if avail else None)


def decide(inp: dict) -> dict:
    """Input keys: node, target_btl, evidence, prereqs [{node,status,last_evidence_at}], exam_mode, help, now, methods,
    last_method, recent_tags, tag_methods, consecutive_errors, remediation_cycles, review_due, visited, return_node, config."""
    cfg = config(inp.get("config"))
    node, now = inp["node"], _t(inp["now"])
    m = mastery(inp["evidence"], inp["target_btl"], cfg)
    out = {"policy": VERSION, "node": node, "mastery": m, "target": node, "return_node": inp.get("return_node") or node, "method": None,
           "probe_node": None, "review_at": None}

    def done(action, reason, **kw):
        return out | {"action": action, "reason": reason} | kw

    if inp.get("exam_mode"):
        return done("hold", "controlled_assessment")
    if inp.get("help"):
        return done("alternative", "help_requested", method=_method(inp))
    if inp.get("recall_failed") and m["status"] == "verified":  # reopen this concept only; marks are untouched
        out["mastery"] = m | {"status": "revision"}
        meth = _method(inp)
        return done("alternative" if meth else "review", "recall_failed", method=meth)
    if inp.get("review_due"):
        return done("review", "recall_due")
    if m["status"] == "verified":
        days = cfg["review_days"][0] if not m["retained"] else cfg["review_days"][-1]
        return done("advance", "mastery_retained" if m["retained"] else "mastery_provisional", review_at=(now + timedelta(days=days)).isoformat())
    visited = set(inp.get("visited") or [])
    prereqs = [p for p in inp["prereqs"] if p["node"] not in visited]  # loop guard
    gap = next((p for p in prereqs if p["status"] == "support"), None)
    if gap:
        return done("remediate", "prerequisite_gap", target=gap["node"], probe_node=gap["node"])
    errs = inp.get("consecutive_errors", 0)
    if inp.get("remediation_cycles", 0) >= 2:
        return done("faculty_support", "repeated_remediation")
    if errs >= 3:
        root = next((p["node"] for p in sorted(prereqs, key=lambda p: p["status"] not in ("unknown", None))), None)
        if root:
            return done("probe", "three_errors", target=root, probe_node=root)
    if errs == 2:
        return done("alternative", "two_errors", method=_method(inp))
    if errs == 1:
        return done("hint", "one_error")
    for p in prereqs:
        if p["status"] in ("unknown", None):
            return done("probe", "prerequisite_unassessed", target=p["node"], probe_node=p["node"])
        last = p.get("last_evidence_at")
        if p["status"] == "verified" and last and now - _t(last) > timedelta(days=cfg["stale_days"]):
            return done("review", "prerequisite_stale", target=p["node"])
    if m["status"] == "unknown":
        return done("probe", "no_evidence", probe_node=node)
    if m["dims"].get("application") is not None and m["dims"]["application"] < cfg["critical_min"]:
        return done("practice", "weak_application")
    if m["missing"]:
        return done("practice", f"missing_{m['missing'][0]}")
    if m["unaided"] and not m["transfer"]:
        return done("practice_transfer", "needs_transfer")
    return done("practice", "build_evidence")


if __name__ == "__main__":
    t = "2026-01-01T00:00:00+00:00"
    def ev(i, ok, dim="application", hinted=False, ctx="shop", tr=False, at=t):
        return {"item": i, "correct": ok, "dimension": dim, "hinted": hinted, "btl": 3, "context": ctx, "transfer": tr, "at": at}
    base = {"node": "N", "target_btl": 3, "prereqs": [], "now": t, "methods": ["row_simulation", "trace"], "evidence": []}
    assert decide(base)["action"] == "probe"
    good = [ev("a", True), ev("b", True, ctx="bank", tr=True), ev("c", True, "conceptual"), ev("d", True, "higher_reasoning"), ev("e", True, "explanation")]
    assert decide(base | {"evidence": good})["action"] == "advance"
    two = base | {"evidence": [*good[:1], ev("x", False), ev("y", False)], "consecutive_errors": 2, "last_method": "row_simulation"}
    assert decide(two)["method"] == "trace"
    print("policy ok")
