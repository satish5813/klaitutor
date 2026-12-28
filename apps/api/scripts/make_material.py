"""Make a picture and a whiteboard explainer video for each topic of a DRAFT version, from the approved notes.
Free: local image model, macOS voice, headless Chrome. Everything lands as draft assets; nothing reaches learners until accepted in Review & release.
  PYTHONPATH=. uv run python scripts/make_material.py VERSION_ID [--nodes A,B] [--limit N] [--no-image] [--no-video]"""
import argparse
import sys
import time

from sqlalchemy import select

from app import media
from app.db import SessionLocal
from app.models import Asset, CourseVersion, User


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("version")
    ap.add_argument("--nodes", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-image", action="store_true")
    ap.add_argument("--no-video", action="store_true")
    a = ap.parse_args()
    db = SessionLocal()
    v = db.get(CourseVersion, a.version)
    if v is None or v.status != "draft":
        print("needs a draft version")
        return 1
    who = db.scalar(select(User.id).where(User.email == "admin@demo.example.org"))
    q = select(Asset).where(Asset.version_id == v.id, Asset.kind == "lesson", Asset.language == "en", Asset.status == "approved")
    lessons = {x.node_id: x for x in db.scalars(q)}
    nodes = [n for n in (a.nodes.split(",") if a.nodes else sorted(lessons)) if n in lessons]
    if a.limit:
        nodes = nodes[:a.limit]
    print(f"{len(nodes)} topics", flush=True)
    for k, node in enumerate(nodes, 1):
        t0 = time.time()
        try:
            media.make(db, v, node, lessons[node], who, image=not a.no_image, video=not a.no_video)
            print(f"[{k}/{len(nodes)}] {node} ok in {round(time.time() - t0)}s", flush=True)
        except Exception as e:  # one topic failing must not stop the rest; it is retried on the next run
            db.rollback()
            print(f"[{k}/{len(nodes)}] {node} FAILED: {str(e)[:200]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
