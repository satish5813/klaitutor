"""Step 26 · ERP integration: status, preview with conflict report, idempotent sync. Read-only towards the ERP."""
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import erp
from app.db import get_db
from app.errors import ApiError
from app.models import ErpSync
from app.security import Principal, audit, require

router = APIRouter(tags=["erp"])


class PreviewIn(BaseModel):
    feed: erp.Feed | None = None  # an uploaded export or a staff spreadsheet; omitted = read the configured source
    source: Literal["upload", "spreadsheet"] = "upload"


class SyncIn(PreviewIn):
    feed_hash: str = Field(pattern="^[0-9a-f]{64}$")


def _feed(body: PreviewIn) -> tuple[erp.Feed, str]:
    if body.feed is not None:
        return body.feed, body.source
    try:
        return erp.fetch()
    except erp.SourceError as e:
        raise ApiError(503, "erp_unavailable", str(e))


def _run(s: ErpSync) -> dict:
    return {"id": str(s.id), "source": s.source, "status": s.status, "counts": s.counts, "conflicts": s.conflicts, "feed_hash": s.feed_hash,
            "created_at": s.created_at.isoformat()}


@router.get("/integrations/erp")
def erp_status(db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator", "auditor"))):
    runs = db.scalars(select(ErpSync).where(ErpSync.tenant_id == p.tenant_id).order_by(ErpSync.created_at.desc()).limit(20))
    return {"status": erp.status(), "writes_to_erp": False, "runs": [_run(s) for s in runs]}


@router.post("/integrations/erp/preview")
def erp_preview(body: PreviewIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin", "coordinator"))):
    feed, source = _feed(body)
    pv = erp.preview(db, p.tenant_id, feed, source)
    audit(db, request, p, "erp.preview", "erp", "", source=source, counts=pv["counts"])
    db.commit()
    return {k: v for k, v in pv.items() if not k.startswith("_")}


@router.post("/integrations/erp/sync")
def erp_sync(body: SyncIn, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require("admin"))):
    feed, source = _feed(body)
    try:
        s, replayed = erp.apply(db, p.tenant_id, feed, source, body.feed_hash, p.id)
    except ValueError:
        raise ApiError(409, "feed_changed", "The feed changed since the preview. Preview again before applying.")
    if not replayed:
        audit(db, request, p, "erp.sync", "erp_sync", s.id, source=source, counts=s.counts)
    db.commit()
    return {**_run(s), "replayed": replayed}
