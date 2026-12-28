"""The local model: its status, and the settings a fine-tune would use. Nothing here trains by itself; training is run by a person
on this machine from the exported files, and a tuned model is only switched on after it beats the current one on the held-out pairs."""
import json
import re
import time
from datetime import timedelta
from pathlib import Path

import httpx
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session

from app.config import settings

# Starting values for a 3B model on a 16 GB Apple-silicon Mac with MLX LoRA (low-rank adapters). Estimates, to be tuned on the first run.
PARAMETERS = [
    ("base_model", "Qwen/Qwen2.5-3B-Instruct", "The small model that is adapted. Same family as the one running now."),
    ("method", "LoRA (small adapter files)", "Only a few million extra weights are trained; the base model is unchanged and the adapter can be switched off."),
    ("train_on", "Approved FAQ answers + approved notes", "Approved name-free answers and the lessons' own text, as pairs from fixed templates."),
    ("loss_on", "Answer only", "The question is not learned, only how to answer (mask_prompt)."),
    ("lora_layers", "16", "How many of the model's top layers get adapters (num_layers)."),
    ("batch_size", "2", "Examples per step. Small, to fit in 16 GB beside the web, API and database."),
    ("learning_rate", "2e-5", "Step size. Low on purpose: a small, careful nudge."),
    ("steps", "100 to 400", "A copy-and-cite task: test loss was near zero by step 100, so more steps add little."),
    ("max_seq_length", "1536", "Longest example in tokens. The app's prompt with its evidence is about 700 tokens."),
    ("held_out", "About 1 topic in 6", "Whole topics are held back, never trained on; the tuned model is compared with the current one on them."),
    ("promote_if", "Better on held-out, still grounded", "Answers must stay inside the cited passages and not get worse; otherwise the adapter is not used."),
]


def status() -> dict:
    out = {"model": settings.local_llm_model, "url": settings.local_llm_url, "reachable": False, "installed": []}
    try:
        r = httpx.get(f"{settings.local_llm_url}/api/tags", timeout=2)
        out["installed"] = [m["name"] for m in r.json().get("models", [])]
        out["reachable"] = True
    except (httpx.HTTPError, ValueError):
        pass
    return out


def command(steps: int) -> str:
    return ("mlx_lm.lora --model Qwen/Qwen2.5-3B-Instruct --train --fine-tune-type lora --data ./training-data --mask-prompt "
            f"--num-layers 16 --batch-size 2 --learning-rate 2e-5 --iters {steps} --max-seq-length 1536 --grad-checkpoint --adapter-path ./assistant-adapter")


# ---------------------------------------------------------------- the admin dashboard's numbers (real counts, nothing estimated unless labelled)

DIR = Path(__file__).resolve().parents[1] / "var" / "slm"
MIN_GROUP = 3  # a slip is shown only when this many different learners made it


def usage(db: Session, tenant_id) -> dict:
    """Calls, speed and cost by where the answer was written: this server's small model, or a paid provider. Sample-draft rows are not real calls."""
    from app.models import ModelUsage
    rows = db.execute(select(ModelUsage.provider, ModelUsage.purpose, func.count(), func.avg(ModelUsage.latency_ms), func.avg(ModelUsage.input_tokens),
                             func.avg(ModelUsage.output_tokens), func.sum(ModelUsage.cost_paise), func.sum(ModelUsage.input_tokens + ModelUsage.output_tokens),
                             func.min(ModelUsage.created_at)).where(ModelUsage.tenant_id == tenant_id, ModelUsage.provider != "fixture")
                      .group_by(ModelUsage.provider, ModelUsage.purpose)).all()
    out = {"local": {"calls": 0, "tokens": 0, "since": None, "by_purpose": []}, "paid": {"calls": 0, "tokens": 0, "rupees": 0.0, "by_purpose": []}}
    for prov, purpose, n, ms, tin, tout, paise, toks, first in rows:
        side = out["local" if prov == "local" else "paid"]
        side["calls"] += n
        side["tokens"] += int(toks or 0)
        if side is out["paid"]:
            side["rupees"] = round(side["rupees"] + float(paise or 0) / 100, 2)
        else:
            side["since"] = min(filter(None, [side["since"], first])) if side["since"] else first
        side["by_purpose"].append({"purpose": purpose, "calls": n, "seconds": round(float(ms or 0) / 1000, 1), "in_tokens": round(float(tin or 0)),
                                   "out_tokens": round(float(tout or 0)), "rupees": round(float(paise or 0) / 100, 2)})
    for side in out.values():
        side["avg_seconds"] = round(sum(x["seconds"] * x["calls"] for x in side["by_purpose"]) / side["calls"], 1) if side["calls"] else None
    out["paid"]["courses"] = db.scalar(select(func.count(func.distinct(ModelUsage.course_id))).where(  # courses the paid drafting was spent on
        ModelUsage.tenant_id == tenant_id, ModelUsage.provider.notin_(["local", "fixture"]), ModelUsage.course_id.is_not(None)))
    paid_rate = out["paid"]["rupees"] / out["paid"]["tokens"] if out["paid"]["tokens"] else 0
    out["saved_rupees_estimate"] = round(out["local"]["tokens"] * paid_rate, 2)  # local tokens priced at the paid providers' average rate so far
    if out["local"]["since"]:
        out["local"]["since"] = out["local"]["since"].date().isoformat()
    return out


def material(db: Session, vid) -> dict:
    """How much of the approved course material the small model can use and was trained on."""
    from app import doubts
    from app.models import KnowledgeNode
    ps = doubts.passages(db, vid, None, "en")
    notes = [p for p in ps if not p["id"].startswith("src:")]
    kinds: dict = {}
    for p in notes:
        k = re.sub(r"\d+$", "", p["id"].rsplit("#", 1)[-1])
        kinds[k] = kinds.get(k, 0) + 1
    from app.models import Item
    topics = db.scalar(select(func.count()).select_from(KnowledgeNode).where(KnowledgeNode.version_id == vid))
    bank = dict(db.execute(select(Item.type, func.count()).where(Item.version_id == vid).group_by(Item.type)).all())
    return {"topics": topics, "bank": bank, "topics_with_notes": len({p["node"] for p in notes if p["node"]}), "note_passages": len(notes), "by_kind": kinds,
            "source_pages": len(ps) - len(notes)}


def _run(log: Path) -> dict | None:
    try:
        txt = re.sub(r"\x1b\[[0-9;]*m", "", log.read_text(errors="ignore"))
    except OSError:
        return None
    total = re.search(r"batch · iters\s+\d+ · (\d+)", txt)
    steps = [(int(a), float(b)) for a, b in re.findall(r"^\s+(\d+)\s+([0-9.]+) [▲▼]", txt, re.M)]
    vals = [(int(a), float(b)) for a, b in re.findall(r"^\s+(\d+)\s+val ([0-9.]+)", txt, re.M)]
    if not steps and not vals:
        return None
    step, of = (steps[-1][0] if steps else 0), (int(total.group(1)) if total else None)
    return {"name": log.stem, "step": step, "of": of, "percent": min(100, round(100 * step / of)) if of else None,
            "train_loss": steps[-1][1] if steps else None, "first_val_loss": vals[0][1] if vals else None,
            "last_val_loss": vals[-1][1] if vals else None, "running": log.stat().st_mtime > time.time() - 600,
            "trainable": (lambda m: m and {"percent": float(m[1]), "millions": float(m[2]), "of_millions": float(m[3])})(
                re.search(r"Trainable parameters: ([0-9.]+)% \(([0-9.]+)M/([0-9.]+)M\)", txt))}


def training() -> dict:
    """Runs found on this machine (logs and held-out comparisons written by scripts/slm). A run that is not here has not been done here."""
    runs = [r for r in (_run(p) for p in sorted(DIR.glob("train*.log"))) if r]
    try:
        results = json.loads((DIR / "results.json").read_text())
    except (OSError, ValueError):
        results = []
    data = {}
    for n in ("train", "valid"):
        try:
            data[n] = sum(1 for _ in (DIR / "data" / f"{n}.jsonl").open())
        except OSError:
            pass
    lora = {}
    if cfgs := sorted(DIR.glob("adapter*/adapter_config.json"), key=lambda p: p.stat().st_mtime):
        c = json.loads(cfgs[-1].read_text())  # the newest adapter's settings, as mlx-lm wrote them
        lora = {"layers": c.get("num_layers"), "rank": (c.get("lora_parameters") or {}).get("rank"), "model": c.get("model")}
    return {"runs": runs, "results": results, "examples": data, "lora": lora}


def slips(db: Session, vid) -> list[dict]:
    """Class-wide slips from scored practice and quiz answers: the misconception, how many answers, how many different learners (3 or more only)."""
    from app.models import Asset, Attempt, Response
    q = select(Response.tag, func.count(), func.count(func.distinct(Response.user_id))).join(Attempt, Attempt.id == Response.attempt_id)
    rows = db.execute(q.where(Response.version_id == vid, Response.correct.is_(False), Response.repeat.is_(False), Response.tag.is_not(None),
                              Attempt.kind != "exam").group_by(Response.tag).order_by(func.count().desc())).all()
    text = {a.content.get("id"): a.content.get("text") for a in db.scalars(select(Asset).where(Asset.version_id == vid, Asset.kind == "misconception"))}
    return [{"slip": text.get(t) or t, "answers": n, "learners": u} for t, n, u in rows if u >= MIN_GROUP][:6]


AREAS = [("notes", "Notes: what, why, analogy, mistakes, recap"), ("terms", "Key terms"), ("examples", "Worked examples"), ("two", "Two-note answers"),
         ("refusals", "Saying 'not in the notes'")]


def _area(ex: dict) -> tuple[str, str | None]:
    """Which skill a training example teaches, and its topic, read from the example itself."""
    out = json.loads(ex["messages"][2]["content"])
    node = re.search(r'"node": "([^"]+)"', ex["messages"][1]["content"])
    cites = out.get("citations") or []
    if not out.get("supported"):
        area = "refusals"
    elif out.get("worked_example"):
        area = "examples"
    elif len(cites) > 1:
        area = "two"
    elif cites and "#term" in cites[0]:
        area = "terms"
    else:
        area = "notes"
    return area, node.group(1) if node else None


def areas(db: Session, vid, run: dict | None) -> list[dict]:
    """What each skill has in the training data, how many topics it covers, and how far the current run has got. Every area is trained together
    (examples are shuffled), so an area's progress is the run's progress. The learner-slips area is built apart and is in no run until the next."""
    from app.models import KnowledgeNode
    topics = db.scalar(select(func.count()).select_from(KnowledgeNode).where(KnowledgeNode.version_id == vid)) or 0
    seen: dict = {k: {"train": 0, "valid": 0, "nodes": set()} for k, _ in AREAS}
    for split in ("train", "valid"):
        try:
            for line in (DIR / "data" / f"{split}.jsonl").open():
                k, node = _area(json.loads(line))
                seen[k][split] += 1
                if node and k != "refusals":
                    seen[k]["nodes"].add(node)
        except (OSError, ValueError, KeyError, IndexError):
            continue
    pct = run["percent"] if run and run.get("percent") is not None else 0
    out = [{"key": k, "label": label, "train": seen[k]["train"], "valid": seen[k]["valid"], "topics": len(seen[k]["nodes"]), "of_topics": topics,
            "trained_percent": pct} for k, label in AREAS]
    n = sum(1 for _ in _slip_lines())
    out.append({"key": "slips", "label": "Class-level learner slips (3+ learners)", "train": n, "valid": 0, "topics": 0, "of_topics": topics,
                "trained_percent": 0})
    return out


def _slip_lines():
    try:
        yield from (DIR / "data" / "slips.jsonl").open()
    except OSError:
        return


def behaviour(db: Session, vid, offering_id) -> dict:
    """How the class answers, for the admin's training view. Class totals only, and nothing at all below 3 learners. No names, no answer text."""
    from app.models import Attempt, Enrollment, KnowledgeNode, Response
    ids = list(db.scalars(select(Enrollment.user_id).where(Enrollment.offering_id == offering_id, Enrollment.status == "active")))
    base = (Response.version_id == vid, Response.user_id.in_(ids), Response.repeat.is_(False), Response.correct.is_not(None), Attempt.kind != "exam")
    q = select(func.count(), func.count(func.distinct(Response.user_id)), func.sum(func.cast(Response.correct, Integer)),
               func.sum(func.cast(Response.hinted, Integer))).join(Attempt, Attempt.id == Response.attempt_id)
    n, people, right, hinted = db.execute(q.where(*base)).one()
    if not ids or (people or 0) < MIN_GROUP:
        return {"shown": False, "note": f"Class patterns appear once {MIN_GROUP} learners have answered."}
    rows = db.execute(select(Response.node_id, func.count(), func.count(func.distinct(Response.user_id)), func.sum(func.cast(Response.correct, Integer)))
                      .join(Attempt, Attempt.id == Response.attempt_id).where(*base).group_by(Response.node_id)).all()
    names = {k.external_id: k.name for k in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid))}
    weak = sorted(({"topic": names.get(t, t), "answers": c, "learners": u, "wrong_percent": round(100 * (c - (r or 0)) / c)}
                   for t, c, u, r in rows if u >= MIN_GROUP and c >= 5), key=lambda x: -x["wrong_percent"])[:5]
    hours = [0] * 24
    for (at,) in db.execute(select(Response.created_at).join(Attempt, Attempt.id == Response.attempt_id).where(*base)):
        hours[(at + timedelta(hours=5, minutes=30)).hour] += 1
    from app.models import TopicMark
    flags: dict = {}
    for node, marks in db.execute(select(TopicMark.node_id, TopicMark.marks).where(TopicMark.version_id == vid, TopicMark.user_id.in_(ids))):
        for m in marks:
            flags.setdefault(node, {}).setdefault(m, 0)
            flags[node][m] += 1  # one row per learner and topic, so this counts different learners
    asked = sorted(({"topic": names.get(k, k), "doubt": v.get("doubt", 0), "example": v.get("example", 0), "read": v.get("read", 0)} for k, v in flags.items()
                    if v.get("doubt", 0) >= MIN_GROUP or v.get("example", 0) >= MIN_GROUP), key=lambda x: -(x["doubt"] + x["example"]))[:5]
    return {"shown": True, "learners": people, "answers": n, "right_percent": round(100 * (right or 0) / n), "hint_percent": round(100 * (hinted or 0) / n),
            "weakest_topics": weak, "by_hour": hours, "flagged_topics": asked}


def teaching(db: Session, tenant_id, vid, offering_id) -> dict:
    """Did the suggested ways of learning help, how sure the small model was of its answers, and how long it took. Counts and averages only."""
    from app.models import Faq, MethodFeedback, ModelUsage
    fb = db.execute(select(MethodFeedback.method, MethodFeedback.outcome, func.count(), func.count(func.distinct(MethodFeedback.user_id)))
                    .where(MethodFeedback.version_id == vid).group_by(MethodFeedback.method, MethodFeedback.outcome)).all()
    methods: dict = {}
    for m, o, c, u in fb:
        d = methods.setdefault(m, {"method": m, "opened": 0, "helped": 0, "not_helped": 0, "dismissed": 0, "learners": 0})
        d[o] = d.get(o, 0) + c
        d["learners"] = max(d["learners"], u)
    shown = sorted((d for d in methods.values() if d["learners"] >= MIN_GROUP), key=lambda d: -(d["helped"] + d["not_helped"]))
    for d in shown:
        votes = d["helped"] + d["not_helped"]
        d["helped_percent"] = round(100 * d["helped"] / votes) if votes else None
    faq = db.execute(select(func.coalesce(func.sum(Faq.helpful), 0), func.coalesce(func.sum(Faq.not_helpful), 0))
                     .where(Faq.version_id == vid, Faq.status == "approved")).one()
    rows = db.execute(select(ModelUsage.purpose, ModelUsage.outcome, ModelUsage.latency_ms, ModelUsage.confidence)
                      .where(ModelUsage.tenant_id == tenant_id, ModelUsage.provider == "local").order_by(ModelUsage.created_at.desc()).limit(2000)).all()
    by: dict = {}
    for purpose, outcome, ms, conf in rows:
        d = by.setdefault(purpose, {"purpose": purpose, "calls": 0, "declined": 0, "conf": [], "ms": []})
        d["calls"] += 1
        d["declined"] += outcome == "declined"
        d["ms"].append(ms)
        if conf is not None:
            d["conf"].append(float(conf))
    model = []
    for d in by.values():
        ms, cf = sorted(d["ms"]), d["conf"]
        model.append({"purpose": d["purpose"], "calls": d["calls"], "declined": d["declined"], "rated": len(cf),
                      "avg_confidence": round(100 * sum(cf) / len(cf)) if cf else None,
                      "high": sum(c >= 0.6 for c in cf), "medium": sum(0.3 <= c < 0.6 for c in cf), "low": sum(c < 0.3 for c in cf),
                      "p50_seconds": round(ms[len(ms) // 2] / 1000, 1), "p90_seconds": round(ms[int(len(ms) * 0.9)] / 1000, 1)})
    return {"methods": shown, "faq": {"helpful": int(faq[0]), "not_helpful": int(faq[1])}, "model": sorted(model, key=lambda x: -x["calls"])}
