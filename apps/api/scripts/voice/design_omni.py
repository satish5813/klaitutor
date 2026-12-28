"""Design a new voice from words (OmniVoice voice design), no recording needed. Run with the OmniVoice environment:
var/voice/venv-omni/bin/python -I scripts/voice/design_omni.py "female, young adult, moderate pitch, indian accent" OUT_PREFIX SEED [SEED ...]
Writes OUT_PREFIX.<seed>.wav for each seed; the same seed gives the same voice, so pick one and keep it."""
import sys

import soundfile as sf
import torch
from omnivoice import OmniVoice

TEXT = "Welcome to this lesson. Today we will take one idea from your notes and look at it slowly, one small step at a time."
instruct, prefix, seeds = sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3:]]
model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="mps" if torch.backends.mps.is_available() else "cpu", dtype=torch.float16)
for sd in seeds:
    torch.manual_seed(sd)
    a = model.generate(text=TEXT, instruct=instruct, language="en")[0]
    sf.write(f"{prefix}.{sd}.wav", torch.as_tensor(a).float().cpu().numpy(), 24000)
    print(f"seed {sd}: {len(a) / 24000:.1f}s", flush=True)
