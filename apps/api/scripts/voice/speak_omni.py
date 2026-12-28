"""Say each text in a reference voice (OmniVoice). Run with its own environment: var/voice/venv-omni/bin/python -I scripts/voice/speak_omni.py spec.json
spec = {"ref": clip.wav (3-10 s, same language as the text), "ref_text": what the clip says, "language": "en", "items": [{"text": ..., "out": ....wav}]}."""
import json
import re
import sys

import soundfile as sf
import torch
from omnivoice import OmniVoice

spec = json.load(open(sys.argv[1]))
model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="mps" if torch.backends.mps.is_available() else "cpu", dtype=torch.float16)
gap = torch.zeros(int(24000 * 0.18)).numpy()
for it in spec["items"]:
    parts = []
    for s in re.findall(r"[^.!?]+[.!?]*", it["text"]):
        if s.strip():
            a = model.generate(text=s.strip(), ref_audio=spec["ref"], ref_text=spec["ref_text"], language=spec.get("language", "en"))[0]
            print(f"  {len(s)} chars -> {len(a) / 24000:.1f}s", flush=True)
            parts += [a, gap]
    sf.write(it["out"], torch.cat([torch.as_tensor(p) for p in parts]).numpy(), 24000)
