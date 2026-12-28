"""Re-make the DRAFT whiteboard videos of a version in the course's saved narration voice (same assets, same ids, still draft; nothing is published).
Slow and free (local voice model). Safe to stop and run again: videos already in the course voice are skipped.
  PYTHONPATH=. uv run python scripts/renarrate.py VERSION_ID [--limit N]"""
import argparse
import sys
import time
from pathlib import Path

from sqlalchemy import select

from app import explainer, illustrate, media
from app.db import SessionLocal
from app.models import Asset, CourseVersion


STOP = Path("var/voice/renarrate.stop")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("version")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    db = SessionLocal()
    v = db.get(CourseVersion, a.version)
    voice = media.course_voice(db, v) if v and v.status == "draft" else None
    if voice is None:
        print("needs a draft version and a course voice (recorded or the female one) with a voice model installed")
        return 1
    kind = media.voice_kind(voice)
    mine = select(Asset).where(Asset.version_id == v.id)
    lessons = {x.node_id: x for x in db.scalars(mine.where(Asset.kind == "lesson", Asset.language == "en", Asset.status == "approved"))}
    vids = [x for x in db.scalars(mine.where(Asset.kind == "video", Asset.origin == "program"))
            if x.content.get("state") == "ready" and x.content.get("voice") != kind and x.node_id in lessons]
    vids = vids[:a.limit] if a.limit else vids
    print(f"{len(vids)} videos to re-make", flush=True)
    for k, vid in enumerate(vids, 1):
        if STOP.exists():  # "Stop" on the course page: finish the video in hand, then end
            STOP.unlink(missing_ok=True)
            print("stopped on request", flush=True)
            break
        t0, les = time.time(), lessons[vid.node_id]
        try:
            imgs = db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == vid.node_id, Asset.kind == "image", Asset.status != "rejected"))
            img = next((i for i in imgs if i.content.get("role") != "concept_map"), None)  # the illustration, not the concept map
            pic = str((illustrate.OUT / f"{img.id}.png").resolve()) if img and (illustrate.OUT / f"{img.id}.png").exists() else None
            title = les.content.get("title") or vid.node_id
            scs = explainer.scenes(les.content, title, pic)
            tmp = explainer.OUT / f"{vid.id}.new.mp4"
            secs = explainer.render(title, scs, tmp, voice=voice)
            Path(tmp).replace(explainer.OUT / f"{vid.id}.mp4")
            vid.content = vid.content | {"seconds": round(secs), "voice": kind, "scenes": [s["type"] for s in scs]}
            db.commit()
            print(f"[{k}/{len(vids)}] {vid.node_id} ok in {round(time.time() - t0)}s, video {round(secs)}s", flush=True)
        except Exception as e:  # one failing must not stop the rest; the old video stays until it is replaced
            db.rollback()
            print(f"[{k}/{len(vids)}] {vid.node_id} FAILED: {str(e)[:200]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
