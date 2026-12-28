"""Demo: a teach-the-formula explainer for one topic: the case -> the formula -> what each part means -> the same case solved with it.
Facts and maths come from the approved notes and from code: the case, the formula, the notes' own substitution (matched to the formula by
position), every number and every sum. The local SLM (qwen2.5:3b) writes only words: the opening, the meaning of each part, what A, B and
each number mean in the case, the answer sentence and the recap. Code checks those words (no new numbers, no symbols, right A and B).
Run from apps/api: PYTHONPATH=. uv run python scripts/explainer/formula_video.py <version_id> <node> <out.mp4> [--dry]
With no arguments it runs its own checks. The video is a local file for review only: it is not added to any course version."""

import json
import re
import sys
import time
import httpx
from pathlib import Path
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Asset, CourseVersion, KnowledgeNode
from app import explainer, illustrate, media

P = explainer.plain


def cut(t, n=90):
    return explainer.cut(t, n).replace("rupees ", "₹")  # the screen shows ₹; only the voice says rupees


NUM = r"\d+(?:\.\d+)?"


def words(t: str) -> str:
    """A formula as a teacher would say it: P(A|B) -> probability of A given B."""
    t = re.sub(r"P\(\s*([^|()]+?)\s*\|\s*([^()]+?)\s*\)", r"probability of \1 given \2", t)
    return re.sub(r"P\(\s*([^()]+?)\s*\)", r"probability of \1", t).replace("×", "times")


def dot(t: str) -> str:
    return t.strip().rstrip(".") + "."


def f2(x: float) -> str:
    return f"{x:.2f}"


def tex(t: str) -> str:
    return (
        re.sub(r"\s+", " ", t.replace("\\mid", " | ").replace("\\,", " × ").replace("\\cdot", " × ").replace("\\times", " × "))
        .replace("( ", "(")
        .replace(" )", ")")
        .strip()
    )


def formula(what: str) -> tuple[str, str, str] | None:
    """The first a = num/den formula in the notes' LaTeX, as text."""
    for seg in re.findall(r"\\\((.+?)\\\)", what):
        if "\\frac" in seg and "=" in seg:
            lhs, rhs = seg.split("=", 1)
            if m := re.match(r"\s*\\frac\{(.*)\}\{(.*)\}\s*$", rhs):
                return tex(lhs), tex(m[1]), tex(m[2])
    return None


def ev(x: str) -> float:
    x = x.replace("×", "*").replace("÷", "/").replace("−", "-").strip()
    assert re.fullmatch(r"[\d.\s+\-*/()]+", x), x
    return eval(x, {"__builtins__": {}})  # only digits and operators reach eval


def top_split(t: str) -> tuple[str, str]:
    """'a / (b)' split at the division sign outside brackets."""
    depth = 0
    for i, c in enumerate(t):
        depth += (c == "(") - (c == ")")
        if c == "/" and depth == 0:
            return t[:i].strip(), t[i + 1 :].strip()
    raise ValueError(t)


def solve(fx: tuple[str, str, str], calc: str) -> dict:
    """The notes' substitution (e.g. 'P(success | positive) = 0.8×0.6 / (0.8×0.6 + 0.3×0.4)') matched to the formula by position:
    each factor on top gets its number, the bottom is added up, and all arithmetic is done here, never by the model."""
    lhs, num, den = fx
    case_lhs, rhs = calc.split("=", 1)
    a, b = re.match(r"\s*P\(\s*(.+?)\s*\|\s*(.+?)\s*\)", case_lhs).groups()
    nc, dc = top_split(rhs)
    dc = dc[1:-1] if dc.startswith("(") and dc.endswith(")") else dc
    names, nums = [x.strip() for x in num.split("×")], [x.strip() for x in nc.split("×")]
    assert len(names) == len(nums), (names, nums)
    top, terms = ev(nc), [ev(t) for t in dc.split("+")]
    bottom = sum(terms)

    def sp(t):
        return re.sub(r"\s*([×+])\s*", r" \1 ", t).strip()

    return {
        "a": a,
        "b": b,
        "values": dict(zip(names, nums, strict=False)) | {den: f2(bottom)},
        "answer": top / bottom,
        "show": [
            f"{num} = {sp(nc)} = {f2(top)}",
            f"{den} = {sp(dc)} = {' + '.join(map(f2, terms))} = {f2(bottom)}",
            f"{lhs} = {f2(top)} / {f2(bottom)} = {f2(top / bottom)}",
        ],
        "say": [
            f"On top, {words(num)}: {sp(nc).replace('×', 'times')} is {f2(top)}.",
            f"Below, {words(den)}: {sp(dc).replace('×', 'times').replace('+', 'plus')} is {f2(bottom)}.",
            f"So {words(lhs)} is {f2(top)} divided by {f2(bottom)}, which is {f2(top / bottom)}.",
        ],
    }


def ask(notes: dict, parts: list[str], sol: dict, temp: float) -> dict:
    n = len(parts)
    schema = {
        "type": "object",
        "required": ["hook", "formula_name", "meanings", "a", "b", "answer", "recap"],
        "properties": {
            "hook": {"type": "string"},
            "formula_name": {"type": "string"},
            "a": {"type": "string"},
            "b": {"type": "string"},
            "answer": {"type": "string"},
            "meanings": {"type": "array", "items": {"type": "string"}, "minItems": n, "maxItems": n},
            "recap": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 3},
        },
    }
    facts = "; ".join(f"{k} = {v}" for k, v in sol["values"].items())
    system = (
        "You write the words of a short explainer video that teaches a formula through the case study in the approved notes. Use only facts "
        "and numbers from the notes and from the FACTS line; never invent any. hook: two spoken sentences that set up the notes' case "
        "(the worked example, not the analogy) and ask the question the formula answers, without the answer. "
        f"formula_name: the formula's name. meanings: exactly {n} short meanings, one for each of {', '.join(parts)} in order, each at most "
        f"12 words, in the words of the case, without repeating the symbol. a: A in the case, b: B in the case, each at most 6 words "
        f"(A is '{sol['a']}', B is '{sol['b']}'). answer: one or two sentences answering the "
        f"hook's question with the result {f2(sol['answer'])}. recap: 2 or 3 short sentences. Spoken text has no symbols: say 'probability "
        "of A given B', not P(A|B). A part with no bar has no condition: P(B) is the chance of B overall, in every case. Reply with JSON only."
    )
    r = httpx.post(
        "http://localhost:11434/api/chat",
        timeout=300,
        json={
            "model": "qwen2.5:3b",
            "stream": False,
            "format": schema,
            "options": {"temperature": temp, "num_predict": 1000, "num_ctx": 8192},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"FACTS: {facts}; result {f2(sol['answer'])}\nNOTES:\n" + json.dumps(notes, ensure_ascii=False)},
            ],
        },
    )
    sb = json.loads(r.json()["message"]["content"])

    def strip(m):
        return re.sub(r"^\s*(?:P\([^()]*\)|probability of [^:]*)\s*:\s*", "", m)

    for k in ("hook", "answer", "a", "b"):
        sb[k] = words(sb[k])
    sb["meanings"], sb["recap"] = [words(strip(x)) for x in sb["meanings"]], [words(x) for x in sb["recap"]]
    return sb


def problems(sb: dict, allowed: set[str], sol: dict, parts: list[str]) -> list[str]:
    n = len(parts)
    said = [sb["hook"], sb["answer"], sb["a"], sb["b"], *sb["meanings"], *sb["recap"]]
    out = [f"number {x} is not in the notes" for x in set(re.findall(NUM, " ".join(said))) - allowed]
    out += [f"formula symbols: {x[:60]}" for x in said if re.search(r"[\\|^{}]|\bP\(", x)]
    out += [f"too long: {x[:40]}" for x in sb["meanings"] + [sb["a"], sb["b"]] if len(x.split()) > 16]
    out += [f"A should be about '{sol['a']}'"] if sol["a"].lower()[:5] not in sb["a"].lower() else []
    out += [f"B should be about '{sol['b']}'"] if sol["b"].lower()[:5] not in sb["b"].lower() else []
    out += ["hook does not set up the case"] if not any(sol[k].lower()[:5] in sb["hook"].lower() for k in ("a", "b")) else []
    out += [f"answer does not give {f2(sol['answer'])}"] if f2(sol["answer"]) not in sb["answer"] and f"{sol['answer']:.0%}" not in sb["answer"] else []
    tok = {"A": sol["a"].lower()[:5], "B": sol["b"].lower()[:5]}
    for p, m in zip(parts, sb["meanings"], strict=False):  # P(B | A) must read 'B ... given A': the classic slip is swapping them
        order = [tok[x] for x in re.findall(r"[AB]", p)]
        at = [m.lower().find(t) for t in order]
        out += [f"meaning of {p} does not say {' then '.join(order)}: {m}"] if -1 in at or at != sorted(at) else []
        out += [f"{p} has no condition but its meaning has one: {m}"] if "|" not in p and re.search(r"\b(given|when|if|after)\b", m, re.I) else []
    return out + ([f"{len(sb['meanings'])} meanings for {n} parts"] if len(sb["meanings"]) != n else [])


def main(V: str, node: str, out: Path) -> None:
    with SessionLocal() as db:
        v = db.get(CourseVersion, V)
        les = db.scalar(
            select(Asset).where(Asset.version_id == V, Asset.node_id == node, Asset.kind == "lesson", Asset.status == "approved", Asset.language == "en")
        ).content
        name = db.scalar(select(KnowledgeNode.name).where(KnowledgeNode.version_id == V, KnowledgeNode.external_id == node))
        pic = db.scalar(
            select(Asset.id).where(Asset.version_id == V, Asset.node_id == node, Asset.kind == "image", Asset.origin == "ai", Asset.status == "approved")
        )
        voice = media.course_voice(db, v)
    fx = formula(les.get("what", ""))
    if not fx:
        sys.exit("no a = num/den formula in these notes; this demo needs one")
    parts = list(dict.fromkeys(re.findall(r"P\([^()]*\)", " ".join(fx))))
    steps = (les.get("worked_example") or {}).get("steps") or []
    case = [s for s in steps if len(s.get("say", "")) > 20]
    step = next((s for s in steps if "/" in s.get("calc", "") and "P(" in s["calc"]), None)
    if not step:
        sys.exit("no worked substitution of the formula in these notes")
    sol = solve(fx, step["calc"])
    assert abs(sol["answer"] - float(re.findall(NUM, step.get("result", ""))[-1])) < 0.005, sol["answer"]  # our sums agree with the notes' result
    notes = {k: les[k] for k in ("what", "why", "worked_example", "key_terms", "recap") if les.get(k)}
    allowed = set(re.findall(NUM, json.dumps(les, ensure_ascii=False))) | set(re.findall(NUM, " ".join(sol["show"])))
    for attempt, temp in enumerate((0.2, 0.4, 0.6, 0.8), 1):
        t = time.time()
        sb = ask(notes, parts, sol, temp)
        bad = problems(sb, allowed, sol, parts)
        print(f"SLM attempt {attempt}: {time.time() - t:.0f}s, problems: {bad or 'none'}", flush=True)
        if not bad:
            break
    else:
        sys.exit("the SLM text did not pass the checks; nothing rendered")
    out.with_suffix(".storyboard.json").write_text(json.dumps(sb | {"code_solution": sol}, ensure_ascii=False, indent=1))
    if "--dry" in sys.argv[4:]:
        return print(json.dumps(sb | {"code_solution": sol}, ensure_ascii=False, indent=1))

    lhs, num, den = fx
    question = (re.findall(r"[^.?!]*\?", sb["hook"]) or [sb["hook"]])[-1].strip()  # the screen shows the question; the voice says the whole hook
    scs = [
        {"type": "title", "heading": cut(name, 70), "items": [cut(question, 150)], "narration": f"{P(name)}. {sb['hook']}"},
        {"type": "list", "heading": "The case", "items": [cut(s["say"], 110) for s in case], "narration": " ".join(dot(words(s["say"])) for s in case)},
    ]
    if pic and les.get("analogy"):
        scs += [s for s in explainer.scenes(les, name, str((illustrate.OUT / f"{pic}.png").resolve())) if s["type"] == "picture"]
    scs += [
        {
            "type": "formula",
            "heading": cut(sb["formula_name"], 50),
            "lhs": lhs,
            "num": num,
            "den": den,
            "items": [],
            "narration": f"Here is {sb['formula_name']}. {words(lhs)} equals {words(num)}, divided by {words(den)}.",
        },
        {
            "type": "terms",
            "heading": "In our case",
            "items": [("A", cut(sb["a"], 60)), ("B", cut(sb["b"], 60))],
            "narration": f"In our case, A is {dot(sb['a'])} B is {dot(sb['b'])}",
        },
        {
            "type": "terms",
            "heading": "Each part, with our numbers",
            "items": [(f"{p} = {sol['values'].get(p, '?')}", cut(m, 70)) for p, m in zip(parts, sb["meanings"], strict=False)],
            "narration": " ".join(
                f"{words(p)}, {dot(m)[:-1]}: " + (f"{sol['values'][p]}." if p in sol["values"] else "this is what we want to find.")
                for p, m in zip(parts, sb["meanings"], strict=False)
            ),
        },
        {"type": "list", "heading": "Solve it", "items": sol["show"], "narration": " ".join(sol["say"])},
        {"type": "ticks", "heading": "The answer", "items": [cut(sb["answer"], 150)], "narration": sb["answer"]},
    ]
    m = (les.get("mistakes") or [{}])[0]
    if m.get("mistake"):
        scs.append(
            {
                "type": "traps",
                "heading": "A common slip",
                "items": [(cut(m["mistake"], 110), cut(m.get("fix", ""), 110))],
                "narration": f"A common slip: {dot(words(m['mistake']))} Instead: {dot(words(m.get('fix', '')))}",
            }
        )
    scs.append(
        {
            "type": "ticks",
            "look": "recap",
            "heading": "To remember",
            "items": [cut(r, 120) for r in sb["recap"]],
            "narration": "To remember. " + " ".join(map(dot, sb["recap"])),
        }
    )
    for s in scs:
        s["narration"] = explainer.speakable(s["narration"])
    t = time.time()
    secs = explainer.render(name, scs, out.resolve(), voice=voice)
    print(
        f"rendered {out} ({secs:.0f}s of video) in {time.time() - t:.0f}s; voice: {'course voice' if voice else 'Mac voice'};",
        f"scenes: {[s['type'] for s in scs]}",
    )


if __name__ == "__main__":
    assert words("P(B | A) × P(A)") == "probability of B given A times probability of A"
    fx = ("P(A | B)", "P(B | A) × P(A)", "P(B)")
    assert formula(r"rule: \(P(A\mid B) = \frac{P(B\mid A)\,P(A)}{P(B)}\).") == fx
    so = solve(fx, "P(success | positive) = 0.8×0.6 / (0.8×0.6 + 0.3×0.4)")
    assert (so["a"], so["b"], so["values"]) == ("success", "positive", {"P(B | A)": "0.8", "P(A)": "0.6", "P(B)": "0.60"}) and f2(so["answer"]) == "0.80", so
    assert so["show"][1] == "P(B) = 0.8 × 0.6 + 0.3 × 0.4 = 0.48 + 0.12 = 0.60", so["show"]
    sbx = {"meanings": ["chance of success given positive", "chance of positive given success", "chance of success", "30% chance of positive if failure"]}
    assert any(
        "no condition" in x
        for x in problems(
            sbx | {"hook": "", "answer": "0.80", "a": "success", "b": "positive", "recap": []}, set(), so, ["P(A | B)", "P(B | A)", "P(A)", "P(B)"]
        )
    )
    if len(sys.argv) >= 4:
        main(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
    else:
        print("checks ok")
