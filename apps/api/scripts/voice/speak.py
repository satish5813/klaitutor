"""Say each text in the saved reference voice (Chatterbox). Run with the voice environment: var/voice/venv/bin/python -I scripts/voice/speak.py spec.json
spec = {"ref": reference.wav, "exaggeration": 0.5, "cfg_weight": 0.5,
"items": [{"text": ..., "out": ....wav, optionally its own exaggeration and cfg_weight}]}.
Higher exaggeration is more expressive; lower cfg_weight is slower and more deliberate.
The model loads once; long texts are spoken a couple of sentences at a time."""
import json
import re
import sys
import time

import torch
import torchaudio as ta
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

spec = json.load(open(sys.argv[1]))
dev = "mps" if torch.backends.mps.is_available() else "cpu"
model = ChatterboxMultilingualTTS.from_pretrained(device=dev)


def chunks(text: str, cap: int = 220) -> list[str]:
    out: list[str] = []
    for s in re.findall(r"[^.!?]+[.!?]*", text):
        s = s.strip()
        if s:
            out.append(f"{out.pop()} {s}" if out and len(out[-1]) + len(s) < cap else s)
    return out


def trim(w: torch.Tensor, sr: int) -> torch.Tensor:
    """Cut the breath, mumble or noise the model sometimes adds before and after the words: keep from the first to the last frame near speech level."""
    n = int(sr * 0.05)
    rms = w[0, : w.shape[1] // n * n].reshape(-1, n).pow(2).mean(1).sqrt()
    voiced = rms[rms > rms.max() * 0.1]
    if not len(voiced):
        return w
    keep = (rms > voiced.median() * 0.4).nonzero().flatten()  # about 8 dB under the usual speech level
    a, b = max(int(keep[0]) * n - int(sr * 0.05), 0), min((int(keep[-1]) + 1) * n + int(sr * 0.12), w.shape[1])
    out = w[:, a:b].clone()
    f = min(int(sr * 0.08), out.shape[1])
    out[:, -f:] *= torch.linspace(1, 0, f)
    return out


def badness(w: torch.Tensor, sr: int) -> float:
    """How much of a piece is noise rather than a voice: seconds of steady noise-like sound at speech level, plus any burst far louder than the voice."""
    x = w[0]
    if x.shape[0] < sr // 2:
        return 0.0
    P = torch.stft(x, n_fft=512, hop_length=160, win_length=400, window=torch.hann_window(400), return_complex=True)
    P = P.abs().pow(2)[10:230] + 1e-10  # about 300 Hz to 7 kHz
    flat = torch.exp(torch.log(P).mean(0)) / P.mean(0)
    db = 10 * torch.log10(P.mean(0))
    med = db[db > db.max() - 25].median()
    noisy = (flat > 0.25) & (db > med - 6)
    run = best = 0
    for v in noisy.tolist():
        run = run + 1 if v else 0
        best = max(best, run)
    return best * 0.01 + max(0.0, float(db.max() - med) - 9) / 6


for k, it in enumerate(spec["items"], 1):
    t0, parts = time.time(), []
    ex, cfg = it.get("exaggeration", spec.get("exaggeration", 0.5)), it.get("cfg_weight", spec.get("cfg_weight", 0.5))
    for c in chunks(it["text"]):
        cap, best = len(c) / 11 + 0.5, None  # speech runs about 15 characters a second; audio far longer than the words is the model babbling on
        for _ in range(3):  # the model sometimes adds noise or a burst: make up to three takes and keep the cleanest
            w = model.generate(c, language_id="en", audio_prompt_path=spec["ref"], exaggeration=ex, cfg_weight=cfg)
            w = trim(w[:, : int(cap * model.sr)], model.sr)
            bad = badness(w, model.sr)
            print(f"  take: {len(c)} chars -> {w.shape[1] / model.sr:.1f}s, noise score {bad:.2f}", flush=True)
            if best is None or bad < best[0]:
                best = (bad, w)
            if bad < 0.3:
                break
        parts += [best[1], torch.zeros(1, int(model.sr * 0.18))]
    ta.save(it["out"], torch.cat(parts, dim=-1), model.sr)
    print(f"scene {k}/{len(spec['items'])} {time.time() - t0:.0f}s", flush=True)
