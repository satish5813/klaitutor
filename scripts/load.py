"""Small load check against a running local API. Signs in as the demo learners and faculty (credentials read from
apps/api/var/dev-credentials.json, never printed), then sends the reads a busy class makes, from N concurrent users,
for a fixed time. Reports requests per second, p50/p95/max latency and errors per endpoint.

Run with the API's environment:  cd apps/api && uv run python ../../scripts/load.py --users 20 --seconds 30
It answers no questions, so learner data is unchanged; staff dashboard reads are audited as usual. Measures this machine only."""
import argparse
import json
import statistics
import threading
import time
from collections import defaultdict
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def session(base: str, email: str, password: str) -> httpx.Client:
    c = httpx.Client(base_url=base, timeout=30)
    r = c.post("/api/v1/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    return c


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8100")
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--seconds", type=int, default=30)
    a = ap.parse_args()
    creds = json.loads((ROOT / "apps/api/var/dev-credentials.json").read_text())
    pw = {k: (v if isinstance(v, str) else v["password"]) for k, v in creds.items()}
    learners = [k for k in pw if k.startswith("learner")]
    probe = session(a.base, learners[0], pw[learners[0]])
    off = probe.get("/api/v1/me/enrollments").json()[0]["offering_id"]
    learner_paths = ["/api/v1/health", "/api/v1/me/enrollments", f"/api/v1/offerings/{off}/my-map",
                     f"/api/v1/me/plan?offering_id={off}&node=W3.1", f"/api/v1/nodes/W3.1/assets?offering_id={off}",
                     f"/api/v1/me/due?offering_id={off}"]
    staff_paths = [f"/api/v1/faculty/cohorts/{off}"]
    stats: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    lock = threading.Lock()
    stop = time.monotonic() + a.seconds

    def worker(i: int) -> None:
        staff = i % 10 == 9  # roughly one staff dashboard per ten learners
        email = "faculty@demo.example.org" if staff else learners[i % len(learners)]
        c = session(a.base, email, pw[email])
        paths = staff_paths if staff else learner_paths
        k = 0
        while time.monotonic() < stop:
            p = paths[k % len(paths)]
            k += 1
            t0 = time.perf_counter()
            try:
                ok = c.get(p).status_code < 500
            except httpx.HTTPError:
                ok = False
            dt = (time.perf_counter() - t0) * 1000
            name = p.split("?")[0].replace(off, "{offering}")
            with lock:
                stats[name].append(dt)
                if not ok:
                    errors[name] += 1

    th = [threading.Thread(target=worker, args=(i,)) for i in range(a.users)]
    t0 = time.monotonic()
    [t.start() for t in th]
    [t.join() for t in th]
    wall = time.monotonic() - t0
    total = sum(len(v) for v in stats.values())
    print(f"{a.users} users, {wall:.0f}s, {total} requests, {total / wall:.1f} req/s, errors {sum(errors.values())}")
    print(f"{'endpoint':52} {'n':>6} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8} {'err':>4}")
    for name, xs in sorted(stats.items()):
        xs.sort()
        p95 = xs[int(0.95 * (len(xs) - 1))]
        print(f"{name:52} {len(xs):>6} {statistics.median(xs):>8.0f} {p95:>8.0f} {xs[-1]:>8.0f} {errors[name]:>4}")


if __name__ == "__main__":
    main()
