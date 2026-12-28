"""A course's narration voice is saved only when the recording passes every quality check."""
import io
import math
import random
import wave

import pytest
from sqlalchemy import select

from app.models import Course, Tenant
from tests import factory as f
from tests.conftest import as_user
from tests.test_12_alternatives import world

API = "/api/v1"


def wav(seconds=25, speech_db=-20.0, noise_db=-65.0, clip=False, stall=0.0) -> bytes:
    """Syllable-like bursts of tone (about 70% of the time) over steady noise; `stall` seconds of silence in the middle."""
    r, rnd, out = 16000, random.Random(3), []
    amp, n_amp = 32768 * 10 ** (speech_db / 20), 32768 * 10 ** (noise_db / 20)
    for i in range(int(seconds * r)):
        t = i / r
        on = (t % 0.35) < 0.25 and not (seconds / 2 <= t < seconds / 2 + stall)
        v = (amp * math.sin(2 * math.pi * 180 * t) * (12 if clip else 1) if on else 0) + rnd.gauss(0, n_amp)
        out.append(max(-32768, min(32767, int(v))))
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(r), w.writeframes(b"".join(x.to_bytes(2, "little", signed=True) for x in out))
    return b.getvalue()


def _send(client, course, data):
    return client.post(f"{API}/courses/{course.id}/voice", files={"file": ("voice.wav", data, "audio/wav")})


@pytest.mark.parametrize("kind,why", [("short", "length"), ("noisy", "noise"), ("quiet", "level"), ("clipped", "clipping"), ("stalled", "pauses")])
def test_a_bad_recording_is_not_saved_and_says_what_to_fix(db, kind, why):
    o, v = world(db)
    course = db.get(Course, v.course_id)
    f.user(db, db.get(Tenant, o.tenant_id), "admin@a.example.org", role="admin")
    db.commit()
    admin = as_user("admin@a.example.org")
    data = {"short": wav(10), "noisy": wav(noise_db=-35), "quiet": wav(speech_db=-45), "clipped": wav(clip=True), "stalled": wav(stall=5)}[kind]
    r = _send(admin, course, data).json()
    assert r["saved"] is False and not next(c for c in r["checks"] if c["key"] == why)["ok"]
    assert "voice" not in (db.scalar(select(Course).where(Course.id == course.id)).settings or {})
    assert admin.get(f"{API}/courses/{course.id}/voice/audio").status_code == 404


def test_a_clean_recording_passes_every_check_and_is_saved(db):
    o, v = world(db)
    course = db.get(Course, v.course_id)
    f.user(db, db.get(Tenant, o.tenant_id), "admin@a.example.org", role="admin")
    db.commit()
    admin = as_user("admin@a.example.org")
    r = _send(admin, course, wav()).json()
    assert r["saved"] is True and all(c["ok"] for c in r["checks"]), r
    db.expire_all()
    assert db.get(Course, course.id).settings["voice"]["seconds"] == r["seconds"]
    a = admin.get(f"{API}/courses/{course.id}/voice/audio")
    assert a.status_code == 200 and a.content[:4] == b"RIFF"
    assert _send(admin, course, b"not audio").status_code == 422


def test_a_quiet_laptop_microphone_is_fine_and_the_latest_attempt_can_be_heard_even_when_not_saved(db):
    o, v = world(db)
    course = db.get(Course, v.course_id)
    f.user(db, db.get(Tenant, o.tenant_id), "admin@a.example.org", role="admin")
    db.commit()
    admin = as_user("admin@a.example.org")
    r = _send(admin, course, wav(speech_db=-37, noise_db=-62)).json()  # low gain, quiet room: clean enough, and loudness is evened out when saved
    assert r["saved"] is True, r
    bad = _send(admin, course, wav(seconds=10)).json()
    assert bad["saved"] is False and bad["metrics"]["snr_db"] > 20
    a = admin.get(f"{API}/courses/{course.id}/voice/audio", params={"attempt": True})  # the failed attempt is playable; the saved voice is unchanged
    assert a.status_code == 200 and a.content[:4] == b"RIFF" and len(a.content) < len(admin.get(f"{API}/courses/{course.id}/voice/audio").content)


def test_a_short_reference_clip_and_the_words_it_holds_are_cut_from_a_recording():
    from app import voicecheck
    clip, words = voicecheck.reference(wav())
    secs = len(voicecheck.decode(clip)) / voicecheck.RATE
    assert 5 <= secs <= 10 and voicecheck.SCRIPT.startswith(words) and 8 <= len(words.split()) <= 25


def test_the_teacher_can_pick_the_designed_female_voice_and_new_videos_use_it(db, monkeypatch, tmp_path):
    from app import media
    o, v = world(db)
    course = db.get(Course, v.course_id)
    f.user(db, db.get(Tenant, o.tenant_id), "admin@a.example.org", role="admin")
    db.commit()
    c = as_user("admin@a.example.org")
    (tmp_path / "female.wav").write_bytes(b"x"), (tmp_path / "female.txt").write_text("hello")
    monkeypatch.setattr(media, "PRESET", tmp_path)
    monkeypatch.setattr(media.explainer, "OMNI_PY", tmp_path / "female.wav")  # any existing file: the voice model counts as installed
    assert c.put(f"{API}/courses/{course.id}/voice/pick", json={"pick": "robot"}).status_code == 422
    assert media.course_voice(db, v) is None  # nothing picked, nothing recorded: the Mac voice
    assert c.put(f"{API}/courses/{course.id}/voice/pick", json={"pick": "female"}).status_code == 200
    db.refresh(course)
    assert media.voice_kind(media.course_voice(db, v)) == "female"
    assert c.get(f"{API}/voice/preset/female").status_code == 200


def test_apply_to_all_starts_one_remake_in_the_picked_voice_and_refuses_a_second(db, monkeypatch, tmp_path):
    from app import media
    from app.routes import voice as rv
    o, v = world(db)
    course = db.get(Course, v.course_id)
    f.user(db, db.get(Tenant, o.tenant_id), "admin@a.example.org", role="admin")
    db.commit()
    c = as_user("admin@a.example.org")
    (tmp_path / "female.wav").write_bytes(b"x"), (tmp_path / "female.txt").write_text("hello")
    monkeypatch.setattr(media, "PRESET", tmp_path)
    monkeypatch.setattr(media.explainer, "OMNI_PY", tmp_path / "female.wav")
    monkeypatch.setattr(rv, "LOG", tmp_path / "renarrate.log")
    monkeypatch.setattr(rv, "STOP", tmp_path / "renarrate.stop")
    v.status = "draft"
    db.commit()
    started, running = [], [False]
    monkeypatch.setattr(rv.subprocess, "Popen", lambda cmd, **k: started.append(cmd) or running.__setitem__(0, True))
    monkeypatch.setattr(rv.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0 if running[0] else 1})())
    url = f"{API}/courses/{course.id}/voice/apply"
    assert c.post(url).status_code == 409  # no voice picked or recorded yet
    c.put(f"{API}/courses/{course.id}/voice/pick", json={"pick": "female"})
    r = c.post(url)
    assert r.status_code == 200, r.text
    assert len(started) == 1 and started[0][-1] == str(v.id)
    assert c.post(url).status_code == 409 and len(started) == 1  # one at a time
    (tmp_path / "renarrate.log").write_text("5 videos to re-make\n[1/5] A ok in 9s, video 3s\n[2/5] B FAILED: x\n")
    assert c.get(url).json() == {"running": True, "done": 1, "of": 5, "failed": 1}
    assert c.post(url + "/stop").status_code == 200 and (tmp_path / "renarrate.stop").exists()
