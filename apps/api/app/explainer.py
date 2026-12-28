"""Whiteboard-style explainer videos made from a topic's approved notes, with no model: the scenes are the notes' own sentences, steps, diagrams, terms and
mistakes, narrated by the Mac's built-in voice and drawn by headless Chrome (scripts/explainer). So nothing is invented, it is free, and it runs offline.
Output is a draft `video` asset that goes through Review & release like any material."""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "scripts" / "explainer"
OUT = Path("var/clips")
VOICE, RATE = "Rishi", "165"  # an Indian-English voice that ships with macOS
CLONE_PY = Path("var/voice/venv/bin/python")  # the voice environment (Chatterbox); a course's own recorded voice is cloned with it


def plain(t: str) -> str:
    t = re.sub(r"\\\(|\\\)|\\\[|\\\]|\$\$|[*_`]", "", str(t or ""))
    return re.sub(r"\s+", " ", t.replace("→", " to ").replace("₹", "rupees ")).strip()


SAY = {"÷": " divided by ", "×": " times ", "=": " equals ", "%": " percent", "≥": " at least ", "≤": " at most ", ">": " more than ", "<": " less than ",
       "+": " plus ", "&": " and ", "(": ", ", ")": ", ", "≈": " about ", "→": " to "}


def speakable(t: str) -> str:
    """Symbols a voice model would mumble or garble, as the words a teacher would say."""
    for k, v in SAY.items():
        t = t.replace(k, v)
    t = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"\s+", " ", t))
    return re.sub(r",+([.;:!?])", r"\1", re.sub(r",{2,}", ",", t)).strip(" ,")


def sentences(t: str, n: int, cap: int = 260) -> str:
    out = ""
    for s in re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", plain(t))[:n]:
        if len(out) + len(s) > cap and out:
            break
        out += s
    return out.strip()


def cut(t: str, n: int = 90) -> str:
    t = plain(t)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def scenes(lesson: dict, name: str, picture: str | None = None) -> list[dict]:
    """Scenes in teaching order from whatever the notes have; each has what is drawn (`items`) and what is said (`narration`)."""
    out: list[dict] = []
    what = sentences(lesson.get("what") or (lesson.get("recap") or [""])[0], 2)
    out.append({"type": "title", "heading": cut(name, 70), "items": [cut(what, 150)], "narration": f"{plain(name)}. {what}"})
    if lesson.get("why"):
        why = sentences(lesson["why"], 2)
        out.append({"type": "ticks", "heading": "Why it matters", "items": [cut(why, 150)], "narration": why})
    if picture and lesson.get("analogy"):
        ana = sentences(lesson["analogy"], 2)
        out.append({"type": "picture", "heading": "Think of it like this", "items": [cut(ana, 170)], "narration": ana, "image": picture})
    steps = [s.get("say", "") for s in (lesson.get("worked_example") or {}).get("steps") or [] if s.get("say")][:5]
    ideas = steps if len(steps) >= 2 else [s.get("big_idea", "") for s in lesson.get("sections") or [] if s.get("big_idea")][:4]
    if len(ideas) >= 2:
        out.append({"type": "list", "heading": "Step by step" if steps else "The main ideas", "items": [cut(i) for i in ideas],
                    "narration": " ".join(f"{'Step ' if steps else 'Idea '}{k}. {sentences(i, 1, 170)}" for k, i in enumerate(ideas, 1))})
    for d in (lesson.get("diagrams") or [])[:2]:
        nodes = d.get("nodes") or []
        if len(nodes) < 2:
            continue
        said = ", then ".join(plain(n.get("label", "")) for n in nodes)
        sp = {"heading": cut(d.get("title", "The idea in a picture"), 60), "narration": f"{plain(d.get('title', ''))}. {said}."}
        if d.get("kind") == "tree" or any((n.get("parent") or -1) >= 0 and n["parent"] != i - 1 for i, n in enumerate(nodes) if i):
            depth = []
            for i, n in enumerate(nodes):
                depth.append(0 if (n.get("parent", -1) or -1) < 0 else depth[n["parent"]] + 1 if n["parent"] < i else 1)
            levels = [[cut(n["label"], 40) for i, n in enumerate(nodes) if depth[i] == k] for k in range(max(depth) + 1)]
            out.append({"type": "tree", "levels": [lv for lv in levels if lv], "items": [], **sp})
        else:
            out.append({"type": "flow", "items": [cut(n["label"], 40) for n in nodes[:6]], **sp})
    terms = [(plain(t["term"]), cut(t["meaning"], 80)) for t in (lesson.get("key_terms") or [])[:4]]
    if terms:
        out.append({"type": "terms", "heading": "Words to know", "items": terms, "narration": " ".join(f"{a}: {sentences(b, 1, 120)}" for a, b in terms)})
    slips = [(cut(m.get("mistake", ""), 110), cut(m.get("fix", ""), 110)) for m in (lesson.get("mistakes") or [])[:2] if m.get("mistake")]
    if slips:
        out.append({"type": "traps", "heading": "A common slip", "items": slips,
                    "narration": " ".join(f"A common slip: {sentences(a, 1, 150)}" + (f" Instead: {sentences(b, 1, 150)}" if b else "") for a, b in slips)})
    recap = [r for r in lesson.get("recap") or [] if r][:3]
    if recap:
        out.append({"type": "ticks", "look": "recap", "heading": "To remember", "items": [cut(sentences(r, 1, 150), 120) for r in recap],
                    "narration": "To remember. " + " ".join(sentences(r, 1, 150) for r in recap)})
    return out


def _run(cmd: list[str], **kw) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"{cmd[0]} failed: {(r.stderr or r.stdout)[:900]}")
    return r.stdout


def _seconds(path: Path) -> float:
    return float(_run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]))


OMNI_PY = Path("var/voice/venv-omni/bin/python")  # OmniVoice: faster and cleaner; used when the reference clip has a `.txt` beside it with what it says


def cloned_voice_ready() -> bool:
    return CLONE_PY.exists() or OMNI_PY.exists()


def _clone(scs: list[dict], ref: Path, d: Path) -> list[Path]:
    """Every scene's narration in the recorded voice, one model load. Slow (several times real time on a laptop); free."""
    outs = [d / f"c{i}.wav" for i in range(len(scs))]
    items = [{"text": speakable(s["narration"]), "out": str(o)} for s, o in zip(scs, outs, strict=True)]
    txt = ref.with_suffix(".txt")
    omni = OMNI_PY.exists() and txt.exists()
    (d / "speak.json").write_text(json.dumps({"ref": str(ref.resolve()), "ref_text": txt.read_text().strip() if omni else "", "items": items}))
    hf = "hf-omni" if omni else "hf"
    env = {**os.environ, "HF_HOME": str(Path(f"var/voice/{hf}").resolve()), "HF_HUB_OFFLINE": "1" if omni else "0", "PYTORCH_ENABLE_MPS_FALLBACK": "1"}
    py, script = (OMNI_PY, "speak_omni.py") if omni else (CLONE_PY, "speak.py")
    log = _run([str(py), "-I", str(HERE.parent / "voice" / script), str(d / "speak.json")], env=env, timeout=4 * 3600)
    Path("var/voice/last_speak.log").write_text(log)  # which takes were kept and their noise scores
    return outs


def render(title: str, scs: list[dict], out: Path, voice: Path | None = None) -> float:
    """Narrate each scene (in the course's recorded voice when `voice` is given, else the Mac voice), draw, mux to one MP4. Returns seconds."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        d = Path(td)
        wavs = []
        spoken = _clone(scs, voice, d) if voice else None
        for i, s in enumerate(scs):
            aiff = spoken[i] if spoken else d / f"s{i}.aiff"
            if not spoken:
                _run(["say", "-v", VOICE, "-r", RATE, "-o", str(aiff), s["narration"]])
            s["audio"] = _seconds(aiff)
            s["dur"] = s["audio"] + 1.0
            wav = d / f"s{i}.wav"
            _run(["ffmpeg", "-y", "-i", str(aiff), "-af", f"apad=whole_dur={s['dur']:.3f}", "-ar", "44100", "-ac", "1", str(wav)])
            wavs.append(wav)
        (d / "list.txt").write_text("".join(f"file '{w}'\n" for w in wavs))
        _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(d / "list.txt"), "-c", "copy", str(d / "all.wav")])
        (d / "spec.json").write_text(json.dumps({"title": title, "scenes": scs}))
        _run(["node", str(HERE / "render.mjs"), str(d / "spec.json"), str(d / "silent.mp4")], timeout=1800)
        _run(["ffmpeg", "-y", "-i", str(d / "silent.mp4"), "-i", str(d / "all.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-shortest",
              "-movflags", "+faststart", str(out)])
    return sum(s["dur"] for s in scs)
