"""Staff-made illustrations. A local image model (FLUX.2 klein 4B through mflux, on this machine, free) draws one friendly picture of a topic's analogy.
It is saved as a draft `image` asset and reaches learners only after review and release, like any material. A picture is mood and analogy, never a
diagram or anything that must be exact: a diffusion model draws words literally, so the prompt forbids text and the notes' own diagrams stay code-drawn."""
import subprocess
import threading
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Asset

MODEL, BIN, OUT = Path("var/slm/image/flux2-klein-4b"), Path("var/slm/venv/bin/mflux-generate-flux2"), Path("var/illustrations")
STYLE = "Simple friendly flat-colour illustration, soft colours, plain light background. No text, no letters, no numbers, no logos. "
NAME = "FLUX.2 klein 4B"
_one_at_a_time = threading.Lock()  # one picture at a time: the Mac also serves the tutor's small language model


def available() -> bool:
    return MODEL.is_dir() and BIN.exists()


def idea_of(lesson: dict) -> str:
    """The picture idea the notes carry (`illustration`), else the analogy section, as one short sentence."""
    if (lesson.get("illustration") or "").strip():
        return lesson["illustration"].strip()[:300]
    for s in lesson.get("sections") or []:
        if s.get("name") == "analogy" and s.get("text"):
            return s["text"].strip().split("\n")[0][:300]
    return (lesson.get("analogy") or "").strip()[:300]


def draw(path: Path, prompt: str, seed: int) -> None:
    """One 512 x 512 picture, 4-bit, 4 steps: about 40 seconds and 8 GB of memory on an M-series Mac."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(BIN), "--model", str(MODEL), "--base-model", "flux2-klein-4b", "--quantize", "4", "--prompt", prompt,
           "--width", "512", "--height", "512", "--steps", "4", "--seed", str(seed), "--output", str(path)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=900)


def run(asset_id) -> None:
    """Background job: fill in the draft asset when the picture is ready, or say why it failed."""
    with _one_at_a_time, SessionLocal() as db:
        a = db.scalar(select(Asset).where(Asset.id == asset_id))
        if a is None:
            return
        c = dict(a.content)
        try:
            draw(OUT / f"{a.id}.png", c["prompt"], int(c.get("seed", 7)))
            a.content = c | {"state": "ready", "url": f"/api/v1/images/{a.id}"}
        except Exception as e:  # a missing model, out of memory or a timeout: the staff member sees it and can try again
            a.content = c | {"state": "failed", "error": str(e)[:200]}
        db.commit()


def start(asset_id) -> None:
    threading.Thread(target=run, args=(asset_id,), daemon=True).start()
