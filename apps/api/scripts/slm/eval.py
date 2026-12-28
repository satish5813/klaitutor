"""Compare base vs tuned on held-out topics (never trained on). Metrics per example: valid JSON, supported flag right, cites the right passage, answer backed."""
import json, re, sys, time
from mlx_lm import load, generate
from mlx_lm.sample_utils import make_sampler
adapter = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] != "base" else None
N = int(sys.argv[2]) if len(sys.argv) > 2 else 60
rows = [json.loads(x) for x in open("data/valid.jsonl")]
meta = json.load(open("data/valid_meta.json"))
tok = lambda s: {t for t in re.findall(r"[\w]+", s.casefold()) if len(t) > 2}
model, tk = load("mlx-community/Qwen2.5-3B-Instruct-4bit", adapter_path=adapter)
idx = list(range(len(rows)))[:: max(1, len(rows) // N)][:N]
res = {"json": 0, "flag": 0, "cite": 0, "backed": 0, "pos": 0, "neg": 0, "neg_ok": 0}
t0 = time.time()
for i in idx:
    ex, m = rows[i], meta[i]
    prompt = tk.apply_chat_template(ex["messages"][:2], add_generation_prompt=True, tokenize=False)
    out = generate(model, tk, prompt=prompt, max_tokens=400, sampler=make_sampler(temp=0.0))
    try: d = json.loads(out[out.index("{"): out.rindex("}") + 1]); res["json"] += 1
    except Exception: d = None
    if m["pos"]: res["pos"] += 1
    else: res["neg"] += 1
    if not d: continue
    sup = bool(d.get("supported")) and bool(d.get("citations"))
    if sup == m["pos"]: res["flag"] += 1
    if not m["pos"] and not sup: res["neg_ok"] += 1
    if m["pos"] and sup and m["id"] in d.get("citations", []):
        res["cite"] += 1
        ev = ex["messages"][1]["content"].split("EVIDENCE:\n", 1)[1]
        src = re.search(r'<document id="%s">(.*?)</document>' % re.escape(m["id"]), ev, re.S)
        a = tok(d.get("answer", "")); 
        if src and a and len(a & tok(src.group(1))) / len(a) >= 0.15: res["backed"] += 1
n = len(idx)
print(("TUNED" if adapter else "BASE"), f"n={n} ({res['pos']} answerable, {res['neg']} must-refuse) in {time.time()-t0:.0f}s")
print(f"  valid JSON        {res['json']}/{n}")
print(f"  right answer-or-refuse {res['flag']}/{n}")
print(f"  correct refusals  {res['neg_ok']}/{res['neg']}")
print(f"  cites right note  {res['cite']}/{res['pos']}")
print(f"  answer backed     {res['backed']}/{res['pos']}")
