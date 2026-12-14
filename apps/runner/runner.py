"""Isolated code runner. Standard library only; the API never executes learner code itself.

Each job runs in a fresh child interpreter (`python -I -S`) with CPU, memory, file-size, open-file and process
ceilings, an empty environment, an empty working directory and a wall-clock timeout. SQL runs against a disposable
in-memory SQLite fixture with a deny-by-default authorizer (no ATTACH, PRAGMA, writes or extensions), so a query has
no file or network capability. Only SQL is offered: general-purpose code needs container isolation (see Dockerfile and
docker-compose `runner`), and `/health` reports what isolation is actually present so the API can refuse otherwise.

    RUNNER_TOKEN=… python runner.py --port 8200
"""
import argparse
import hmac
import json
import os
import resource
import socket
import socketserver
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHILD = r'''
import json, socket, sqlite3, sys
def _no_net(*a, **k):
    raise OSError("network is disabled in the runner")
socket.socket = _no_net
socket.create_connection = _no_net
job = json.loads(sys.stdin.read())
q = job["query"]
low = q.strip().rstrip(";").lstrip().lower()
if not (low.startswith("select") or low.startswith("with")) or ";" in q.strip().rstrip(";"):
    print(json.dumps({"ok": False, "code": "invalid", "error": "Only a single SELECT query is allowed."})); sys.exit(0)
con = sqlite3.connect(":memory:")
con.executescript(job["setup"])
READ = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
con.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in READ else sqlite3.SQLITE_DENY)
steps = [0]
def budget():
    steps[0] += 1
    return steps[0] > job.get("max_steps", 5000)
con.set_progress_handler(budget, 1000)
try:
    cur = con.execute(q)
    cols = [d[0] for d in cur.description or []]
    rows = cur.fetchmany(job.get("max_rows", 200))
    print(json.dumps({"ok": True, "columns": cols, "rows": [list(r) for r in rows]}, default=str))
except sqlite3.OperationalError as e:
    msg = str(e)
    t = "interrupted" in msg
    print(json.dumps({"ok": False, "code": "timeout" if t else "error", "error": "The query took too long and was stopped." if t else msg[:300]}))
except sqlite3.Error as e:
    print(json.dumps({"ok": False, "code": "error", "error": str(e)[:300]}))
'''

LIMITS = {"cpu_s": 3, "memory_mb": 256, "files": 32, "output_kb": 256}


def _limit():
    """Applied in the child before exec. Memory (RLIMIT_AS) is not enforced on macOS; the container sets its own."""
    resource.setrlimit(resource.RLIMIT_CPU, (LIMITS["cpu_s"], LIMITS["cpu_s"]))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (LIMITS["files"], LIMITS["files"]))
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
    try:
        resource.setrlimit(resource.RLIMIT_AS, (LIMITS["memory_mb"] << 20, LIMITS["memory_mb"] << 20))
    except (ValueError, OSError):
        pass


def egress_blocked() -> bool:
    try:
        socket.create_connection(("1.1.1.1", 53), timeout=0.5).close()
        return False
    except OSError:
        return True


def isolation() -> dict:
    probe = run_sql({"setup": "create table t(x);", "query": "select 1"})
    return {"process_limits": probe.get("ok") is True, "egress_blocked_host": egress_blocked(), "container": os.path.exists("/.dockerenv"),
            "limits": LIMITS}


def run_sql(job: dict, timeout_s: float = 2.0) -> dict:
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as cwd:
        try:
            p = subprocess.run([sys.executable, "-I", "-S", "-c", CHILD], input=json.dumps(job).encode(), capture_output=True, timeout=timeout_s,
                               env={}, cwd=cwd, preexec_fn=_limit, start_new_session=True)
        except subprocess.TimeoutExpired:
            return {"ok": False, "code": "timeout", "error": "The query took too long and was stopped.", "ms": int(1000 * timeout_s)}
    ms = int(1000 * (time.monotonic() - started))
    out = p.stdout[: LIMITS["output_kb"] << 10]
    if p.returncode != 0 or not out:
        code = "timeout" if p.returncode in (-24, 152) else "error"  # SIGXCPU
        return {"ok": False, "code": code, "error": "The query could not be run." if code == "error" else "The query took too long and was stopped.", "ms": ms}
    try:
        return json.loads(out) | {"ms": ms}
    except ValueError:
        return {"ok": False, "code": "error", "error": "Output was too large.", "ms": ms}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorised(self) -> bool:
        tok = os.environ.get("RUNNER_TOKEN", "")
        return not tok or hmac.compare_digest(self.headers.get("x-runner-token", ""), tok)

    def do_GET(self):
        if self.path != "/health":
            return self._send(404, {"error": "not_found"})
        self._send(200, {"ok": True, "languages": ["sql"], "isolation": ISOLATION})

    def do_POST(self):
        if self.path != "/run":
            return self._send(404, {"error": "not_found"})
        if not self._authorised():
            return self._send(401, {"error": "unauthorised"})
        n = int(self.headers.get("content-length") or 0)
        if n > 256 << 10:
            return self._send(413, {"error": "too_large"})
        try:
            job = json.loads(self.rfile.read(n))
            assert job.get("language") == "sql" and isinstance(job.get("setup"), str) and isinstance(job.get("query"), str)
        except (ValueError, AssertionError):
            return self._send(422, {"error": "bad_job"})
        timeout = min(float(job.get("timeout_ms", 2000)) / 1000, 5.0)
        self._send(200, run_sql({"setup": job["setup"], "query": job["query"], "max_rows": min(int(job.get("max_rows", 200)), 500)}, timeout))

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):  # skip HTTPServer's reverse-DNS lookup of the bind address (slow without DNS)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


ISOLATION: dict = {}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8200)
    a = ap.parse_args()
    ISOLATION.update(isolation())
    print(json.dumps({"listening": f"{a.host}:{a.port}", "isolation": ISOLATION}), flush=True)
    Server((a.host, a.port), Handler).serve_forever()
