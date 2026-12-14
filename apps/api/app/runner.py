"""Client for the isolated runner service (apps/runner). Learner code is never executed in the API or worker."""
import time

import httpx

from app.config import settings


class RunnerUnavailable(Exception):
    pass


_health: dict = {"at": 0.0, "value": None}


def status(fresh: bool = False) -> dict:
    """{available, reason, isolation}. Execution is disabled when no runner is configured, reachable and isolated."""
    if not settings.code_runner_url:
        return {"available": False, "reason": "Code checking is not configured on this server.", "isolation": None}
    if not fresh and time.monotonic() - _health["at"] < 30 and _health["value"]:
        return _health["value"]
    try:
        h = httpx.get(f"{settings.code_runner_url}/health", timeout=2).json()
        iso = h.get("isolation") or {}
        ok = bool(iso.get("process_limits")) and "sql" in h.get("languages", [])
        out = {"available": ok, "reason": None if ok else "The code runner is not isolated, so execution is disabled.", "isolation": iso}
    except (httpx.HTTPError, ValueError):
        out = {"available": False, "reason": "The code runner is not reachable right now.", "isolation": None}
    _health.update(at=time.monotonic(), value=out)
    return out


def available() -> bool:
    return status()["available"]


def sql(setup: str, query: str, timeout_ms: int = 2000, max_rows: int = 200) -> dict:
    """{ok, columns, rows, code, error, ms}. Raises RunnerUnavailable when execution is disabled or the runner is down."""
    st = status()
    if not st["available"]:
        raise RunnerUnavailable(st["reason"])
    tok = settings.runner_token.get_secret_value() if settings.runner_token else ""
    try:
        r = httpx.post(f"{settings.code_runner_url}/run", json={"language": "sql", "setup": setup, "query": query, "timeout_ms": timeout_ms,
                                                              "max_rows": max_rows}, headers={"x-runner-token": tok}, timeout=timeout_ms / 1000 + 5)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        _health.update(at=0.0, value=None)
        raise RunnerUnavailable("The code runner is not reachable right now.") from e
