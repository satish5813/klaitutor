import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import errors
from app.config import settings
from app.logging_setup import setup_logging
from app.routes import ROUTERS

setup_logging()
log = logging.getLogger("app.http")

app = FastAPI(title="Adaptive tutor API", version="0.1.0", openapi_url="/api/v1/openapi.json",
              docs_url="/api/v1/docs", redoc_url=None)
errors.install(app)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex
    rid = rid[:64]
    request.state.request_id = rid
    limit = settings.max_upload_mb * 1024 * 1024 if "multipart" in request.headers.get("content-type", "") \
        else settings.max_json_kb * 1024
    if int(request.headers.get("content-length") or 0) > limit:
        resp = JSONResponse({"error": {"code": "payload_too_large", "message": "Request is too large",
                                       "request_id": rid}}, status_code=413)
    else:
        start = time.perf_counter()
        resp = await call_next(request)
        log.info("%s %s %s %.0fms rid=%s", request.method, request.url.path, resp.status_code,
                 (time.perf_counter() - start) * 1000, rid)
    resp.headers["x-request-id"] = rid
    resp.headers["x-content-type-options"] = "nosniff"
    resp.headers["referrer-policy"] = "same-origin"
    return resp


for r in ROUTERS:
    app.include_router(r, prefix="/api/v1")
