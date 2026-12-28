"""Builds grounded training data in the exact prompt shape the app sends: SYSTEM_RULES + TASK/INPUTS/EVIDENCE -> DoubtOut JSON.
Positives cite the right approved-note passage; negatives (topic not in the evidence, or off-topic) must refuse. Split by topic."""
import json, random
from sqlalchemy import select
from app.db import SessionLocal
from app import doubts, gateway
from app.models import KnowledgeNode
random.seed(7)
VID = __import__("os").environ["SLM_VERSION_ID"]  # the course version whose approved notes to learn from
ASK = ("You are a patient tutor. Answer the learner's question in the answer field, in two or three sentences of easy everyday words, "
       "using only the facts in the passages. If they ask for an example or a case study, put a small concrete example in the worked_example "
       "field: two to four short steps that use the scenario or the analogy from the passages. Learner's question: ")
Q = {"what": ["What is {t}?", "Explain {t} in easy words", "What is the meaning of {t}?", "Define {t} simply", "{t} ante enti?", "tell me about {t}", "{t} explain cheyyi"],
     "why": ["Why does {t} matter?", "Why should I learn {t}?", "Why is {t} useful?", "{t} enduku avasaram?"],
     "analogy": ["Is there an analogy to understand {t}?", "Explain {t} with a simple comparison", "Give me an easy way to picture {t}", "{t} ni example tho cheppu"],
     "failure_mode": ["What goes wrong when people use {t}?", "What mistakes happen with {t}?"],
     "industry_task": ["Where is {t} used in a real job?", "Give a real-world case for {t}"],
     "solution": ["How is {t} solved in practice?", "What is the solution approach for {t}?"],
     "mistake": ["What is a common mistake with {t}?", "What traps should I avoid in {t}?", "{t} lo common mistakes emiti?"],
     "recap": ["Give me a quick recap of {t}", "Summarise {t} in one line", "{t} short ga cheppu"]}
TERM_Q = ["What does {x} mean?", "Define {x}", "{x} ante enti?", "Explain the term {x} simply"]
EX_Q = ["Show me a worked example of {t}", "Give me a simple example of {t}", "I need a case study for {t}", "{t} example tho explain cheyyi"]
OFF = ["What is the capital of Mongolia?", "Who won the 1998 football world cup?", "How do I bake a chocolate cake?", "What is the boiling point of water?",
       "Write a poem about the sea", "Who is the prime minister of Japan?", "How far is the moon?", "Translate hello to French"]
REFUSE = {"answer": "The approved notes do not cover this, so I can't answer it from them. Please ask your teacher.", "worked_example": "", "check_question": "",
          "citations": [], "supported": False, "gaps": ["not in the approved notes"]}
with SessionLocal() as db:
    names = {n.external_id: n.name for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == VID))}
    ps = [p for p in doubts.passages(db, VID, None, "en") if not p["id"].startswith("src:") and p["node"] and p["text"].strip()]
nodes = sorted({p["node"] for p in ps})
random.shuffle(nodes)
valid_nodes = set(nodes[: max(3, len(nodes) // 6)])
def kind(p):
    k = p["id"].rsplit("#", 1)[-1].rstrip("0123456789")
    return k if k in Q or k == "term" else None
def example(q, spans, out, node):
    inputs = {"question": ASK + q, "language": "en", "node": node}
    sysm, user = gateway.build_prompt("doubts", inputs, spans)
    return {"messages": [{"role": "system", "content": sysm}, {"role": "user", "content": user}, {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)}]}
train, valid, meta = [], [], []
def put(ex, node, pos_id=None, pos=True):
    (valid if node in valid_nodes else train).append(ex)
    if node in valid_nodes:
        meta.append({"pos": pos, "id": pos_id})
by_node = {}
for p in ps:
    by_node.setdefault(p["node"], []).append(p)
for p in ps:
    k = kind(p)
    if not k or len(p["text"]) < 30:
        continue
    topic = names.get(p["node"], p["node"])
    others = [x for x in ps if x["node"] != p["node"]]
    if k == "term":
        term = p["text"].split(":", 1)[0]
        qs = [q.format(x=term) for q in random.sample(TERM_Q, 3)]
    else:
        qs = [q.format(t=topic) for q in random.sample(Q[k], min(3, len(Q[k])))]
    for q in qs:
        spans = [{"id": p["id"], "text": p["text"]}] + [{"id": x["id"], "text": x["text"]} for x in random.sample(others, 3)]
        random.shuffle(spans)
        ans = p["text"].split(": ", 1)[1] if k == "term" and ": " in p["text"] else p["text"]
        out = {"answer": ans[:420], "worked_example": "", "check_question": "", "citations": [p["id"]], "supported": True, "gaps": []}
        put(example(q, spans, out, p["node"]), p["node"], p["id"])
    spans = [{"id": x["id"], "text": x["text"]} for x in random.sample(others, 4)]
    put(example((random.choice(Q[k]).format(t=topic) if k != "term" else TERM_Q[0].format(x=p["text"].split(":", 1)[0])), spans, REFUSE, p["node"]), p["node"], None, False)
# two-passage answers (what + why) and example requests (worked_example from the topic's example steps or analogy)
for node, group in by_node.items():
    topic = names.get(node, node)
    what = next((x for x in group if x["id"].endswith("#what")), None)
    why = next((x for x in group if x["id"].endswith("#why")), None)
    ana = next((x for x in group if x["id"].endswith("#analogy")), None)
    steps = [x for x in group if "#example" in x["id"]]
    others = [x for x in ps if x["node"] != node]
    if what and why:
        spans = [{"id": x["id"], "text": x["text"]} for x in (what, why, *random.sample(others, 2))]
        random.shuffle(spans)
        out = {"answer": (what["text"][:260] + " " + why["text"][:260]), "worked_example": "", "check_question": "", "citations": [what["id"], why["id"]], "supported": True, "gaps": []}
        put(example(f"What is {topic} and why does it matter?", spans, out, node), node, what["id"])
    src = steps or ([ana] if ana else [])
    if what and src:
        spans = [{"id": x["id"], "text": x["text"]} for x in (what, *src[:4], *random.sample(others, 1))]
        random.shuffle(spans)
        ex_text = " ".join(f"Step {i + 1}: {x['text'].strip()}" for i, x in enumerate(src[:4]))[:560] if steps else ana["text"][:420]
        out = {"answer": what["text"][:300], "worked_example": ex_text, "check_question": "", "citations": [what["id"], *[x["id"] for x in src[:4]]], "supported": True, "gaps": []}
        put(example(random.choice(EX_Q).format(t=topic), spans, out, node), node, what["id"])
for q in OFF * 12:
    own = random.sample(ps, 4)
    spans = [{"id": x["id"], "text": x["text"]} for x in own]
    (train if random.random() < 0.8 else valid).append(example(q, spans, REFUSE, own[0]["node"]))
random.shuffle(train)
# keep meta aligned with valid: rebuild valid list order = as appended, so recompute meta for off-topic extras
valid_meta = []
for ex in valid:
    out = json.loads(ex["messages"][2]["content"]); u = ex["messages"][1]["content"]
    ev = u.split("EVIDENCE:\n", 1)[1]
    valid_meta.append({"pos": out["supported"], "id": out["citations"][0] if out["citations"] else None})
for name, rows in (("train", train), ("valid", valid)):
    with open(f"var/slm/data/{name}.jsonl", "w") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
json.dump(valid_meta, open("var/slm/data/valid_meta.json", "w"))
print(len(ps), "note passages;", len(nodes), "topics;", len(valid_nodes), "held out; train", len(train), "valid", len(valid))
print("avg prompt chars", sum(len(r["messages"][1]["content"]) for r in train) // len(train))
