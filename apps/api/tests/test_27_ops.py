"""Step 27 · operations: migrations from an empty database match the models and reverse cleanly; a backup restores into a
new database with the same rows. Both use throwaway databases this test creates and drops; existing databases are never
touched (restore refuses an existing name)."""
import os
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select, text

from app.db import engine
from app.models import AuditLog, Course, Enrollment, User
from tests import factory as f

ROOT = Path(__file__).resolve().parents[3]
API = ROOT / "apps" / "api"
HEAD = max(p.name.split("_")[0] for p in (API / "migrations" / "versions").glob("0*.py"))  # newest revision id
pytestmark = pytest.mark.skipif(subprocess.run(["which", "createdb"], capture_output=True).returncode != 0, reason="PostgreSQL client tools missing")


def scratch(prefix):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    return name, f"postgresql+psycopg://localhost/{name}"


def alembic(url, *args):
    env = {**os.environ, "DATABASE_URL": url}
    r = subprocess.run(["uv", "run", "alembic", *args], cwd=API, env=env, capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout + r.stderr


def test_migrations_from_empty_match_models_and_reverse(db):
    name, url = scratch("tutor_migrate_check")
    subprocess.run(["createdb", name], check=True)
    try:
        alembic(url, "upgrade", "head")
        alembic(url, "check")  # autogenerate finds no difference between the migrated schema and the models
        alembic(url, "downgrade", "0015")
        alembic(url, "upgrade", "head")
        eng = create_engine(url)
        with eng.connect() as c:
            assert c.execute(text("select version_num from alembic_version")).scalar() == HEAD
        eng.dispose()
    finally:
        subprocess.run(["dropdb", "--if-exists", "--force", name], check=True)


def test_backup_restores_into_a_new_database_only(db, tmp_path):
    t = f.tenant(db)
    o = f.offering(db, t)
    for i in range(3):
        f.enroll(db, f.user(db, t, f"r{i}@a.example.org"), o)
    db.add(AuditLog(tenant_id=t.id, action="restore.marker", target_type="test", target_id="1", detail={}))
    db.commit()
    counts = {m.__name__: db.scalar(select(func.count()).select_from(m)) for m in (User, Course, Enrollment, AuditLog)}
    src = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)  # the test database in use
    env = {**os.environ, "BACKUP_DIR": str(tmp_path), "PG_DUMP_URL": src}
    out = subprocess.run(["sh", str(ROOT / "scripts" / "backup.sh")], env=env, capture_output=True, text=True, check=True).stdout
    dump = next(tmp_path.glob("*.sql"))
    assert str(dump) in out
    name, url = scratch("tutor_restore_check")
    try:
        r = subprocess.run(["sh", str(ROOT / "scripts" / "restore.sh"), str(dump), name], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        eng = create_engine(url)
        with eng.connect() as c:
            got = {k: c.execute(text(f'select count(*) from "{m.__tablename__}"')).scalar() for k, m in
                   (("User", User), ("Course", Course), ("Enrollment", Enrollment), ("AuditLog", AuditLog))}
            assert c.execute(text("select version_num from alembic_version")).scalar() == HEAD
        eng.dispose()
        assert got == counts
        again = subprocess.run(["sh", str(ROOT / "scripts" / "restore.sh"), str(dump), name], capture_output=True, text=True)
        assert again.returncode == 3 and "already exists" in again.stdout  # never overwrites
    finally:
        subprocess.run(["dropdb", "--if-exists", "--force", name], check=True)
