"""A picture and a whiteboard explainer video for one topic, made on this machine from the topic's notes (no cloud AI, no cost).
Used by the build (a last step per topic) and by scripts/make_material.py. Both land as DRAFT assets: nothing reaches learners before review and release."""
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import assets, concept, explainer, illustrate, storage
from app.models import Asset, Course, CourseVersion


def _ready(db: Session, v: CourseVersion, node: str, kind: str) -> list[Asset]:
    q = select(Asset).where(Asset.version_id == v.id, Asset.node_id == node, Asset.kind == kind, Asset.origin.in_(("ai", "program")),
                            Asset.status != "rejected")
    return [a for a in db.scalars(q) if a.content.get("state", "ready") == "ready" and (kind != "image" or a.content.get("role") != "concept_map")]


def makeable(lesson: Asset | None) -> str | None:
    """Why this lesson cannot get media (None = it can): outlines, samples and non-English notes are not worth a picture or a spoken video."""
    if lesson is None:
        return "no notes"
    if lesson.language != "en" or lesson.content.get("skeleton") or lesson.origin in ("template", "fixture"):
        return "notes are an outline, a sample or not in English"
    return None


PRESET = Path("var/voice/preset")  # voices designed from words, not recorded: female.wav + female.txt (the clip and what it says)


def preset_ready() -> bool:
    return (PRESET / "female.wav").exists() and (PRESET / "female.txt").exists() and explainer.OMNI_PY.exists()


def voice_kind(voice: Path | None) -> str:
    """What to record on a video: which voice narrated it."""
    return "mac" if voice is None else "female" if voice.parent == PRESET else "course"


def course_voice(db: Session, v: CourseVersion) -> Path | None:
    """The course's narration voice as local files for the voice model, or None (the Mac voice is used) when none is saved or no model is installed.
    The teacher picks the recording they made or the designed female Indian-English voice."""
    c = db.get(Course, v.course_id)
    if c and (c.settings or {}).get("voice_pick") == "female" and preset_ready():
        return PRESET / "female.wav"
    if not (c and (c.settings or {}).get("voice")) or not explainer.cloned_voice_ready():
        return None
    d = Path("var/voice/ref")
    d.mkdir(parents=True, exist_ok=True)
    wav = d / f"{c.id}.wav"
    try:
        wav.write_bytes(storage.get(f"voices/{c.id}.ref.wav"))
        wav.with_suffix(".txt").write_text(storage.get(f"voices/{c.id}.ref.txt").decode())
    except Exception:  # a voice saved before the short clip existed: only Chatterbox can use the whole recording
        wav.with_suffix(".txt").unlink(missing_ok=True)
        if not explainer.CLONE_PY.exists():
            return None
        wav.write_bytes(storage.get(f"voices/{c.id}.wav"))
    return wav


def make(db: Session, v: CourseVersion, node: str, lesson: Asset, who, *, image: bool = True, video: bool = True, diagram: bool = True) -> dict:
    """Skips what already exists, so it is safe to run again. Commits after each piece."""
    les, t0, done = lesson.content, int(time.time()), {}
    title = les.get("title") or node
    if image and illustrate.available() and not _ready(db, v, node, "image") and (idea := illustrate.idea_of(les)):
        c = {"idea": idea, "prompt": illustrate.STYLE + idea, "alt": f"Illustration: {idea[:140]}", "state": "generating", "url": None,
             "model": illustrate.NAME}
        img, _ = assets.save(db, v, f"image:{node}:{t0}", node_id=node, kind="image", content=c, origin="ai", status="draft", user_id=who,
                             note="picture made")
        img.rights = "owned"
        db.flush()
        illustrate.draw(illustrate.OUT / f"{img.id}.png", c["prompt"], 7)
        img.content = c | {"state": "ready", "url": f"/api/v1/images/{img.id}"}
        db.commit()
        done["image"] = str(img.id)
    if diagram and (mid := concept.make(db, v, node, lesson, who)):
        done["diagram"] = mid
    pics = _ready(db, v, node, "image")
    if video and not _ready(db, v, node, "video"):
        pic = str((illustrate.OUT / f"{pics[0].id}.png").resolve()) if pics else None
        scs = explainer.scenes(les, title, pic)
        name = f"{title}: whiteboard explainer"
        vid, _ = assets.save(db, v, f"video:{node}:{t0}", node_id=node, kind="video", content={"title": name, "state": "making"}, origin="program",
                             status="draft", user_id=who, note="explainer made")
        vid.rights = "owned"
        db.flush()
        voice = course_voice(db, v)
        secs = explainer.render(title, scs, explainer.OUT / f"{vid.id}.mp4", voice=voice)
        vid.content = {"title": name, "url": f"/api/v1/clips/{vid.id}", "provider": "local", "embed": None, "start": None, "end": None, "note": "",
                       "ai": True, "seconds": round(secs), "state": "ready", "scenes": [s["type"] for s in scs], "voice": voice_kind(voice)}
        db.commit()
        done["video"] = str(vid.id)
    return done
