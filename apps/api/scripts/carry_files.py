"""After "New draft version": give the cloned videos and pictures their files. Files are named by asset id, and a clone gets new ids,
so each new asset is matched to the one it was copied from (same topic, kind and key) and its files are copied under the new id."""
import json
import shutil
import sys
from pathlib import Path

from sqlalchemy import select

from app import explainer, illustrate
from app.db import SessionLocal
from app.models import Asset, CourseVersion

with SessionLocal() as db:
    nv = db.get(CourseVersion, sys.argv[1])
    old_v = db.get(CourseVersion, nv.based_on_id)
    old = {(a.node_id, a.kind, a.key): a for a in db.scalars(select(Asset).where(Asset.version_id == old_v.id, Asset.kind.in_(("video", "image"))))}
    done = missing = 0
    for a in db.scalars(select(Asset).where(Asset.version_id == nv.id, Asset.kind.in_(("video", "image")))):
        o = old.get((a.node_id, a.kind, a.key))
        folder = explainer.OUT if a.kind == "video" else illustrate.OUT
        files = [f for f in Path(folder).glob(f"{o.id}.*") if ".new." not in f.name] if o else []
        if not files:
            missing += 1
            continue
        for f in files:
            shutil.copy2(f, f.with_name(f.name.replace(str(o.id), str(a.id))))
        a.content = json.loads(json.dumps(a.content).replace(str(o.id), str(a.id)))
        done += 1
    db.commit()
    print(f"copied files for {done} assets; {missing} had no file (never rendered)")
