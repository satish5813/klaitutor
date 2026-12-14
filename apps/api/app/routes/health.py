from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import db as dbmod
from app.config import settings

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live():
    return {"status": "ok"}


@router.get("/health/ready")
@router.get("/health")
def ready():
    checks = {}
    try:
        with dbmod.engine.connect() as conn:
            conn.execute(text("select 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"
    if settings.celery_eager:
        checks["queue"] = "inline"
    else:
        try:
            import redis

            redis.Redis.from_url(settings.redis_url, socket_timeout=1).ping()
            checks["queue"] = "ok"
        except Exception:
            checks["queue"] = "unavailable"
    checks["ai"] = settings.ai_mode
    ok = checks["database"] == "ok" and checks["queue"] != "unavailable"
    return JSONResponse({"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)
