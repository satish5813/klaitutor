"""A course's narration voice: the teacher records it in Course settings and it is saved only when the recording passes every check."""
import logging
import os
import re
import subprocess
import sys
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import media, storage, voicecheck
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import CourseVersion
from app.routes.courses import load_course
from app.security import Principal, audit, require_staff

log = logging.getLogger("app.voice")
router = APIRouter(tags=["voice"])
MAX_MB = 12


@router.post("/courses/{course_id}/voice")
async def record_voice(course_id: uuid.UUID, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                       p: Principal = Depends(require_staff)):
    """Check a recording. Saved (and the course's voice replaced) only when every check passes; otherwise nothing changes and the checks say what to fix."""
    c = load_course(db, p, course_id, write=True)
    data = await file.read(MAX_MB * 1024 * 1024 + 1)
    if len(data) > MAX_MB * 1024 * 1024:
        raise ApiError(413, "payload_too_large", f"Recordings are limited to {MAX_MB} MB")
    try:
        res = voicecheck.analyse(voicecheck.decode(data))
    except ValueError:
        raise ApiError(422, "unreadable_audio", "That recording could not be read. Record it again.") from None
    log.info("voice check course=%s ok=%s seconds=%s %s", c.id, res["ok"], res["seconds"], res["metrics"])  # numbers only, never the audio
    wav = voicecheck.to_wav(data)
    storage.put(f"voices/{c.id}.attempt.wav", wav)  # the latest attempt, so the teacher can listen to what was recorded; replaced each time
    if res["ok"]:
        storage.put(f"voices/{c.id}.wav", wav)
        clip, words = voicecheck.reference(wav)  # what the voice model clones from: a few seconds and the words in them
        storage.put(f"voices/{c.id}.ref.wav", clip)
        storage.put(f"voices/{c.id}.ref.txt", words.encode())
        c.settings = {**(c.settings or {}), "voice": {"seconds": res["seconds"], "saved_at": datetime.now(UTC).isoformat()}}
        audit(db, request, p, "course.voice_saved", "course", c.id, code=c.code, seconds=res["seconds"])
        db.commit()
    return res | {"saved": res["ok"]}


@router.put("/courses/{course_id}/voice/pick")
def pick_voice(course_id: uuid.UUID, body: dict, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Choose which voice narrates new videos: the teacher's own recording ("mine") or the designed female Indian-English voice ("female")."""
    c = load_course(db, p, course_id, write=True)
    pick = body.get("pick")
    if pick not in ("mine", "female"):
        raise ApiError(422, "bad_pick", "pick must be mine or female")
    if pick == "female" and not media.preset_ready():
        raise ApiError(409, "voice_not_installed", "The female voice is not set up on this server yet")
    c.settings = {**(c.settings or {}), "voice_pick": pick}
    audit(db, request, p, "course.voice_pick", "course", c.id, code=c.code, pick=pick)
    db.commit()
    return {"pick": pick}


LOG, STOP = Path("var/voice/renarrate.log"), Path("var/voice/renarrate.stop")


def _job() -> dict:
    """Is a re-narration running, and how far has it got (read from its log; nothing is stored in the database)."""
    running = subprocess.run(["pgrep", "-f", "scripts/renarrate.py"], capture_output=True).returncode == 0
    lines = LOG.read_text(errors="ignore").splitlines() if LOG.exists() else []
    start = max((i for i, ln in enumerate(lines) if "videos to re-make" in ln), default=-1)
    run = lines[start:] if start >= 0 else []
    total = int(m.group(1)) if run and (m := re.match(r"(\d+) videos", run[0])) else 0
    done = sum(" ok in " in ln for ln in run)
    return {"running": running, "done": done, "of": total, "failed": sum("FAILED" in ln for ln in run)}


@router.get("/courses/{course_id}/voice/apply")
def apply_status(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    load_course(db, p, course_id)
    return _job()


@router.post("/courses/{course_id}/voice/apply")
def apply_voice(course_id: uuid.UUID, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Re-make every draft video of the course's working version in the voice picked now. Free and local, slow (minutes per video); videos already in
    that voice are skipped, nothing is published, and the videos are still reviewed in Review & release."""
    c = load_course(db, p, course_id, write=True)
    v = db.scalars(select(CourseVersion).where(CourseVersion.course_id == c.id, CourseVersion.status == "draft").order_by(CourseVersion.number.desc())).first()
    if not v:
        raise ApiError(409, "no_draft", "There is no draft version to re-make videos in")
    if media.course_voice(db, v) is None:
        raise ApiError(409, "no_voice", "Record a voice or pick the woman's voice first, and a voice model must be installed")
    if _job()["running"]:
        raise ApiError(409, "already_running", "Videos are already being re-made. Wait for it to finish, or stop it first.")
    STOP.unlink(missing_ok=True)
    out = open(LOG, "a")
    subprocess.Popen([sys.executable, "scripts/renarrate.py", str(v.id)], stdout=out, stderr=out, start_new_session=True, env={**os.environ, "PYTHONPATH": "."})
    audit(db, request, p, "course.voice_apply_all", "course", c.id, code=c.code, pick=(c.settings or {}).get("voice_pick", "mine"))
    db.commit()
    return {**_job(), "running": True}


@router.post("/courses/{course_id}/voice/apply/stop")
def apply_stop(course_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """Ask a running re-make to stop after the video it is on."""
    load_course(db, p, course_id, write=True)
    STOP.touch()
    return _job()


@router.get("/voice/preset/female")
def preset_audio(p: Principal = Depends(require_staff)):
    """A short sample of the designed female voice, so a teacher can hear it before choosing it."""
    if not media.preset_ready():
        raise not_found("voice")
    return Response((media.PRESET / "female.wav").read_bytes(), media_type="audio/wav", headers={"cache-control": "private, max-age=3600"})


@router.get("/courses/{course_id}/voice/audio")
def voice_audio(course_id: uuid.UUID, attempt: bool = False, db: Session = Depends(get_db), p: Principal = Depends(require_staff)):
    """The saved voice, or with ?attempt=true the latest recording (saved or not)."""
    c = load_course(db, p, course_id)
    if not attempt and not (c.settings or {}).get("voice"):
        raise not_found("voice")
    try:
        data = storage.get(f"voices/{c.id}.{'attempt.' if attempt else ''}wav")
    except Exception:
        raise not_found("voice") from None
    return Response(data, media_type="audio/wav", headers={"cache-control": "private, no-store"})
