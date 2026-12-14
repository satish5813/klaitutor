"""Run the code checks attached to curated or generated material. No model is involved: numbers are recomputed."""
import ast
import operator
import re
import sqlite3

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos}


def arith(expr: str, names: dict | None = None) -> float:
    """Evaluate +-*/ arithmetic over numbers (and given names) only."""
    names = names or {}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, int | float) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id in names:
            return names[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("only arithmetic is allowed")

    if len(expr) > 200:
        raise ValueError("expression too long")
    return ev(ast.parse(expr, mode="eval"))


def sql(setup: str, query: str, max_rows: int = 200) -> list[tuple]:
    """Run a read-only query against a throwaway in-memory sqlite database built from `setup`."""
    if not re.match(r"^\s*(select|with)\b", query, re.I) or ";" in query.strip().rstrip(";"):
        raise ValueError("only a single SELECT query is allowed")
    con = sqlite3.connect(":memory:")
    try:
        steps = [0]

        def budget():
            steps[0] += 1
            return steps[0] > 2000  # abort runaway queries (~2M VM instructions)

        con.set_progress_handler(budget, 1000)
        con.executescript(setup)
        reading = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
        con.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in reading else sqlite3.SQLITE_DENY)
        return con.execute(query).fetchmany(max_rows)
    finally:
        con.close()


def _same(got, expect) -> bool:
    if isinstance(expect, int | float) and isinstance(got, int | float):
        return abs(got - expect) <= 1e-9 * max(1, abs(expect))
    return got == expect


def run_check(c: dict) -> dict:
    try:
        if c.get("kind") == "sql":
            rows = sql(c["setup"], c["query"])
            if "expect_rows" in c:
                got = [list(r) for r in rows]
                ok = sorted(map(repr, got)) == sorted(map(repr, c["expect_rows"]))
            else:
                got = rows[0][0] if rows else None
                ok = _same(got, c["expect"])
        elif c.get("kind") == "expr":
            got = arith(c["expr"], c.get("names"))
            ok = _same(got, c["expect"])
        else:
            return {"claim": c.get("claim", ""), "ok": False, "error": "unknown check kind"}
        return {"claim": c.get("claim", ""), "ok": ok, "got": got, "expect": c.get("expect", c.get("expect_rows"))}
    except Exception as e:  # a broken check is a failed check, never a crash
        return {"claim": c.get("claim", ""), "ok": False, "error": str(e)[:200]}


def run_checks(checks: list[dict]) -> dict:
    results = [run_check(c) for c in checks]
    return {"passed": sum(r["ok"] for r in results), "failed": sum(not r["ok"] for r in results), "results": results}


def checks_of(content: dict) -> list[dict]:
    """Collect checks from lesson content or an alternative's single `check`."""
    out = list(content.get("checks") or [])
    if c := content.get("check"):
        out.append({"kind": "sql", **c, "claim": content.get("title", "activity check")})
    return out


# ---- paraphrase dedupe and variation planning
_WORD = re.compile(r"[\wఀ-౿]+")


def _text(content) -> str:
    if isinstance(content, dict):
        return " ".join(_text(v) for k, v in content.items() if k not in ("checks", "check", "setup", "source_refs"))
    if isinstance(content, list):
        return " ".join(map(_text, content))
    return str(content)


def similarity(a, b) -> float:
    """Token-set Jaccard similarity of two contents."""
    ta, tb = set(_WORD.findall(_text(a).lower())), set(_WORD.findall(_text(b).lower()))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


PARAPHRASE = 0.85


def variations(contexts: list[str], levels: list[str], methods: list[str], existing: set[tuple], cap: int = 100) -> list[dict]:
    """Distinct (context, level, method) combinations, existing ones first, capped at `cap`."""
    combos = [(c, lv, m) for lv in levels for m in methods for c in contexts]
    combos.sort(key=lambda t: t not in existing)
    return [{"context": c, "level": lv, "method": m, "exists": (c, lv, m) in existing} for c, lv, m in combos[:cap]]


if __name__ == "__main__":
    from app.content.demo_lessons import SQL_SETUP
    assert sql(SQL_SETUP, "select count(*) from customers c left join orders o on o.customer_id=c.id") == [(3,)]
    assert arith("30 / 120 * 100") == 25
    for bad in ("__import__('os')", "2 ** 99999"):
        try:
            arith(bad)
            raise SystemExit("unsafe expression accepted")
        except ValueError:
            pass
    assert run_check({"kind": "sql", "setup": SQL_SETUP, "query": "delete from orders", "expect": 0})["ok"] is False
    print("ok")
