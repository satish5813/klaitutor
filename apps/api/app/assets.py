"""Asset storage with versions, fingerprints and dependency invalidation."""
import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Asset, AssetVersion, CourseVersion


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def fingerprint(*, source_hash: str, node: str, language: str, level: str, template: str, template_version: str,
                rules_version: str, model: str, schema_version: str) -> str:
    return digest(locals())


def invalidate(db: Session, version_id, key: str) -> list[str]:
    """Mark assets derived (transitively) from `key` as stale. Returns stale keys."""
    stale, frontier = [], [key]
    while frontier:
        k = frontier.pop()
        for a in db.scalars(select(Asset).where(Asset.version_id == version_id, Asset.depends_on.contains([k]))):
            if a.status != "stale":
                a.status = "stale"
                stale.append(a.key)
                frontier.append(a.key)
    return stale


def save(db: Session, v: CourseVersion, key: str, *, node_id: str, kind: str, content: dict, level: str = "standard",
         language: str = "en", method: str = "", origin: str = "manual", status: str = "draft", depends_on: list | None = None,
         source_refs: list | None = None, fp: str | None = None, user_id=None, note: str = "", is_demo: bool = False) -> tuple[Asset, list[str]]:
    """Create or update an asset. Unchanged content is a no-op; changed content adds a version and invalidates dependants."""
    h = digest(content)
    a = db.scalar(select(Asset).where(Asset.version_id == v.id, Asset.key == key))
    if a and a.content_hash == h and a.status != "stale":
        return a, []
    if a is None:
        a = Asset(tenant_id=v.tenant_id, version_id=v.id, key=key, node_id=node_id, kind=kind, level=level, language=language,
                  method=method, current_no=0, is_demo=is_demo)
        db.add(a)
    a.content, a.content_hash, a.origin, a.status = content, h, origin, status
    a.depends_on, a.source_refs, a.fingerprint = depends_on or a.depends_on or [], source_refs or a.source_refs or [], fp or a.fingerprint
    a.current_no += 1
    a.updated_at = datetime.now(UTC)
    db.flush()
    db.add(AssetVersion(tenant_id=v.tenant_id, asset_id=a.id, number=a.current_no, content=content, note=note, created_by=user_id))
    stale = invalidate(db, v.id, key) if a.current_no > 1 else []
    return a, stale


def out(a: Asset, with_content: bool = True) -> dict:
    d = {"id": str(a.id), "key": a.key, "node_id": a.node_id, "kind": a.kind, "level": a.level, "language": a.language,
         "method": a.method, "status": a.status, "origin": a.origin, "version": a.current_no, "depends_on": a.depends_on,
         "source_refs": a.source_refs, "checks": a.checks, "is_demo": a.is_demo, "rights": a.rights,
         "updated_at": a.updated_at.isoformat() if a.updated_at else None}
    if with_content:
        d["content"] = a.content
    return d
