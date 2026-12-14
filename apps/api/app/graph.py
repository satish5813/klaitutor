"""Pure graph rules: validation, cycle detection, readiness. No database access."""
from collections import defaultdict

HARD = "requires"
TYPES = ("contains", "requires", "recommended", "related", "applies", "assesses")


def find_cycle(edges: list[tuple[str, str]]) -> list[str] | None:
    """Return one cycle as a path [a, b, ..., a] in the directed edge list, else None."""
    adj = defaultdict(list)
    for s, t in edges:
        adj[s].append(t)
    WHITE, GREY, BLACK = 0, 1, 2
    color: dict[str, int] = defaultdict(int)
    stack: list[str] = []

    def visit(n: str) -> list[str] | None:
        color[n] = GREY
        stack.append(n)
        for m in adj[n]:
            if color[m] == GREY:
                return [*stack[stack.index(m):], m]
            if color[m] == WHITE and (found := visit(m)):
                return found
        stack.pop()
        color[n] = BLACK
        return None

    for n in list(adj):
        if color[n] == WHITE and (found := visit(n)):
            return found
    return None


def validate_edges(node_ids: set[str], edges: list[dict], external_ok: set[str] = frozenset()) -> list[dict]:
    """Return a list of problems; empty means valid. Related/recommended cycles are allowed, hard ones are not."""
    problems, seen = [], set()
    for e in edges:
        s, t, typ = e.get("source_id"), e.get("target_id"), e.get("type")
        if not s or not t:
            problems.append({"code": "missing_endpoint", "edge": e})
            continue
        if typ not in TYPES:
            problems.append({"code": "invalid_type", "edge": e})
        if s == t:
            problems.append({"code": "self_link", "edge": e})
        for end in (s, t):
            if end not in node_ids and end not in external_ok:
                problems.append({"code": "dangling", "edge": e, "missing": end})
        if (s, t, typ) in seen:
            problems.append({"code": "duplicate", "edge": e})
        seen.add((s, t, typ))
        btl = e.get("min_btl")
        if btl is not None and not 1 <= int(btl) <= 6:
            problems.append({"code": "invalid_btl", "edge": e})
    cycle = find_cycle([(e["source_id"], e["target_id"]) for e in edges if e.get("type") == HARD and e.get("source_id")])
    if cycle:
        problems.append({"code": "hard_cycle", "path": cycle})
    return problems


def prerequisites(edges: list[dict], node: str) -> list[str]:
    return [e["source_id"] for e in edges if e["type"] == HARD and e["target_id"] == node]


def dependents(edges: list[dict], node: str) -> list[str]:
    return [e["target_id"] for e in edges if e["type"] == HARD and e["source_id"] == node]


def ancestors(edges: list[dict], node: str) -> list[str]:
    """All hard prerequisites, nearest first (BFS), without repeats."""
    out, frontier, seen = [], [node], {node}
    while frontier:
        nxt = []
        for n in frontier:
            for p in prerequisites(edges, n):
                if p not in seen:
                    seen.add(p)
                    out.append(p)
                    nxt.append(p)
        frontier = nxt
    return out


GAP = {"support"}


def readiness(edges: list[dict], status: dict[str, str], node: str) -> dict:
    """Readiness for practice. A demonstrated gap in a hard prerequisite is 'unmet'; missing evidence is 'unassessed'
    (never treated as failure). Reference reading is never locked by readiness."""
    pre = prerequisites(edges, node)
    unmet = [p for p in pre if status.get(p) in GAP]
    unassessed = [p for p in pre if status.get(p, "unknown") == "unknown"]
    return {"ready": not unmet, "unmet": unmet, "unassessed": unassessed, "reading_open": True}
