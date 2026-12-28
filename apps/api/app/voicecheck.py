"""Checks a teacher's voice recording before it can be saved as a course's narration voice. Signal quality only: length, speech present, level, clipping,
background noise, long pauses. It cannot tell whether the right words were read or whether the voice will clone well; a sample is heard before use."""
import math
import subprocess
from array import array

# Light on purpose: heavy denoising leaves a "watery" hiss that the voice model copies (measured), a rumble cut and a gentle denoise do not. Then loudness.
CLEAN = "highpass=f=80,afftdn=nr=12:nf=-50:tn=1,loudnorm=I=-20:TP=-2"
RATE, FRAME = 16000, 800  # 16 kHz, 50 ms frames
MIN_S, MAX_S = 20, 60


def _ffmpeg(data: bytes, *out: str) -> subprocess.CompletedProcess:
    cmd = ["ffmpeg", "-v", "error", "-i", "pipe:0", "-vn", "-ac", "1", *out, "pipe:1"]
    return subprocess.run(cmd, input=data, capture_output=True, timeout=60, check=False)


def decode(data: bytes) -> array:
    """Any common audio or video container to 16 kHz mono 16-bit samples, by ffmpeg."""
    r = _ffmpeg(data, "-ar", str(RATE), "-f", "s16le")
    if r.returncode or not r.stdout:
        raise ValueError("unreadable")
    a = array("h")
    a.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    return a


def _db(x: float) -> float:
    return 20 * math.log10(max(x, 1) / 32768)


def analyse(s: array) -> dict:
    """{"ok": bool, "seconds": float, "checks": [{key, ok, text}]}; each text says what was found and, when it fails, what to change."""
    secs = len(s) / RATE
    lv = [_db(math.sqrt(sum(x * x for x in s[i:i + FRAME]) / FRAME)) for i in range(0, len(s) - FRAME + 1, FRAME)] or [-90.0]
    # room noise: the quietest half second (the 10th-percentile frame is often just a soft word when someone reads without stopping)
    noise = min([sorted(lv)[len(lv) // 10]] + [sum(lv[i:i + 10]) / 10 for i in range(max(len(lv) - 10, 0))])
    on = [x > max(noise + 8, -58) for x in lv]  # speaking, soft syllables included: used for how much is spoken and for pauses
    loud = sorted(x for x in lv if x > max(noise + 15, -55))  # the clearly voiced frames: used for the voice level
    speech = loud[len(loud) // 2] if loud else -90.0
    ratio = sum(on) / len(lv)
    gap = run = 0
    for o in on:
        run = 0 if o else run + 1
        gap = max(gap, run)
    clip = sum(1 for x in s if abs(x) >= 32440) / max(len(s), 1)
    snr = speech - noise
    c: list[tuple[str, bool, str, str]] = [
        ("length", MIN_S <= secs <= MAX_S, f"{secs:.0f} seconds", f"Record between {MIN_S} and {MAX_S} seconds ({secs:.0f} now)."),
        ("speech", ratio >= 0.45, f"speaking {ratio:.0%} of the time", f"Too much silence (speaking {ratio:.0%}). Read the whole text steadily."),
        ("pauses", gap * FRAME / RATE <= 3, "no long pauses", f"A pause of {gap * FRAME / RATE:.0f} seconds. Read straight through; if you slip, begin again."),
        ("level", -42 <= speech <= -10, "voice level is good",
         f"Too quiet ({speech:.0f} dB): move closer." if speech < -42 else f"Too loud ({speech:.0f} dB): move back."),
        ("clipping", clip <= 0.001, "no distortion", f"The sound is distorted ({clip:.1%} of it). Speak a little softer or move back."),
        ("noise", snr >= 18, "quiet background",
         f"Background noise: your voice is only {snr:.0f} dB above it, it needs 18. Fan, AC, traffic or voices? Use a quieter room."),
    ]
    out = [{"key": k, "ok": ok, "text": good if ok else bad} for k, ok, good, bad in c]
    metrics = {"voice_db": round(speech, 1), "noise_db": round(noise, 1), "snr_db": round(snr, 1), "speaking": round(ratio, 2),
               "longest_pause_s": round(gap * FRAME / RATE, 1), "distorted": round(clip, 4)}
    return {"ok": all(x["ok"] for x in out), "seconds": round(secs, 1), "checks": out, "metrics": metrics}


def to_wav(data: bytes) -> bytes:
    """The saved reference: 24 kHz mono WAV (the voice model's rate), steady background noise (fan, AC, hum) gently reduced, loudness evened out."""
    r = _ffmpeg(data, "-af", CLEAN, "-ar", "24000", "-f", "wav")
    if r.returncode or not r.stdout:
        raise ValueError("unreadable")
    return r.stdout


# The words of the recording card's reading script (apps/web/src/components/voice-card.tsx), in the order they are read.
SCRIPT = ("Welcome to this lesson. Today we will take one idea from your notes and look at it slowly, step by step. First we see what it means in plain words. "
          "Then we look at a small example, and we see where learners often slip. Take your time. If something feels unclear, read it again, "
          "and try it yourself before you move on. Small steps, repeated often, are how every skill is built.")


def reference(wav: bytes, target: float = 8.0) -> tuple[bytes, str]:
    """A short clip (about `target` s, cut at the quietest moment) from the start of a saved recording, and the words it holds, for models that clone from
    a few seconds plus what they say. The words are found by spreading the script evenly over the speech, so they can be a word out; a sample is heard."""
    s = decode(wav)
    w, step = 320, 320  # 20 ms
    r = [_db(math.sqrt(sum(x * x for x in s[i:i + w]) / w)) for i in range(0, len(s) - w, step)]
    top = max(r)
    on = [i for i, x in enumerate(r) if x > top - 40]
    a, b = on[0], on[-1] + 1
    words = SCRIPT.split()
    cum = [sum(len(x) + 1 for x in words[:k]) for k in range(1, len(words) + 1)]
    t = a / 50 + (b - a) / 50 * next(c for c, k in zip(cum, range(len(cum)), strict=True) if c / cum[-1] * (b - a) / 50 >= target - 0.01) / cum[-1]
    mid = int(t * 50)
    cut = min(range(mid - 30, mid + 30), key=lambda i: sum(r[i - 2:i + 3]))
    n = max(k for k, c in enumerate(cum) if a / 50 + c / cum[-1] * (b - a) / 50 <= cut / 50 + 0.05) + 1
    secs = cut / 50
    cmd = ["ffmpeg", "-v", "error", "-i", "pipe:0", "-t", f"{secs:.2f}", "-af", f"afade=t=out:st={secs - 0.16:.2f}:d=0.16",
           "-ac", "1", "-ar", "24000", "-f", "wav", "pipe:1"]
    out = subprocess.run(cmd, input=wav, capture_output=True, timeout=60, check=True).stdout
    return out, " ".join(words[:n])
