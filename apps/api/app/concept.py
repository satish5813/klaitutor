"""A concept map of one topic as a picture: the topic's own notes (title, why, key terms, worked example, common slips, recap) laid out as a Mermaid diagram
and drawn to a PNG by headless Chrome. Nothing is invented or summarised by a model: only the notes' sentences, cut at a word when long. Free, offline."""
import re
import subprocess
import time
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "scripts" / "concept"
MERMAID = Path("var/vendor/mermaid.min.js")  # the Mermaid library (MIT), downloaded once; git-ignored


def available() -> bool:
    return MERMAID.exists()


def _t(x, n: int = 120, whole: bool = False) -> str:
    """Notes text as a safe, short Mermaid label: markup and quotes removed (notes are untrusted data), cut at a word."""
    x = str(x or "").replace("<", " less than ").replace(">", " more than ")  # "p < 0.05" keeps its meaning; a tag becomes plain words
    s = re.sub(r"[`#\"\[\]{}|\\]", "", x)
    s = re.sub(r"\s+", " ", s.replace("\n", " ").replace("e.g.", "for example").replace("i.e.", "that is")).strip()
    first = s if whole else re.split(r"(?<=[.!?])\s+(?=[A-Z])", s, maxsplit=1)[0]
    s = first if len(first) <= n else s
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"


def source(c: dict) -> str:
    """A short top-to-bottom flow of the topic: its name, the idea in one line, the steps (the worked example, else the recap's points), one thing to watch
    out for, and the main takeaway. Empty when the notes hold too little to draw. Not an inventory of the notes: a key-terms list is not a flow."""
    n, seen = [0], set()
    L = ["flowchart TB"]

    def node(text: str, cls: str, whole: bool = False) -> str:
        if (key := _t(text, whole=whole)) in seen:  # the same sentence twice (a recap that repeats the idea) adds nothing
            return ""
        seen.add(key)
        n[0] += 1
        L.append(f'  n{n[0]}["{_t(text, whole=whole)}"]:::{cls}')
        return f"n{n[0]}"

    chain = [node(c.get("title") or "Topic", "core")]
    if c.get("what") or c.get("target"):
        chain.append(node(c.get("what") or c["target"], "goal"))
    rec = [r for r in c.get("recap") or [] if r]
    steps = [x for x in ((c.get("worked_example") or {}).get("steps") or []) if isinstance(x, dict) and x.get("say")][:4]
    if steps:
        # what is done and what comes out of it: the code or formula of a step is too much detail for a simple flow
        chain += [node(f"{str(x['say']).rstrip('.')}  →  {x['result']}" if x.get("result") else x["say"], "step", whole=True) for x in steps]
        if rec:
            chain.append(node("Remember: " + str(rec[-1]), "recap"))
    else:
        chain += [node(r, "step") for r in rec[:3]]
        if len(chain) < 4:  # thin notes (a course-page topic): the questions its first section tells you to ask are the steps of the approach
            ask = next((x["ask"] for x in c.get("sections") or [] if isinstance(x, dict) and isinstance(x.get("ask"), list) and len(x["ask"]) >= 2), [])
            chain += [node(q, "step", whole=True) for q in ask[:4]]
    slip = next((m for m in c.get("mistakes") or [] if isinstance(m, dict) and m.get("mistake")), None)
    watch = node(f"Watch out: {slip['mistake']} {slip.get('fix', '')}", "slip", whole=True) if slip else None
    chain = [x for x in chain if x]
    L += [f"  {a} --> {b}" for a, b in pairwise(chain)]
    if watch and len(chain) >= 3:
        L.append(f"  {chain[-1]} -.-> {watch}")
    L += ["  classDef core fill:#1e3a66,stroke:#1e3a66,color:#ffffff,font-weight:bold",
          "  classDef goal fill:#e8eef7,stroke:#1e3a66,color:#14213d",
          "  classDef step fill:#ffffff,stroke:#0f766e,color:#14213d",
          "  classDef recap fill:#e1f1ef,stroke:#0f766e,color:#14213d",
          "  classDef slip fill:#efeaf8,stroke:#7a6aa8,color:#14213d"]
    return "\n".join(L) if len(chain) >= 3 else ""


def maps(db, v, node: str) -> list:
    """The topic's concept-map assets in this version (not rejected)."""
    from sqlalchemy import select

    from app.models import Asset
    return [a for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.node_id == node, Asset.kind == "image", Asset.status != "rejected"))
            if a.content.get("role") == "concept_map"]


def make(db, v, node: str, lesson, who) -> str | None:
    """Draw and save the topic's concept map as a DRAFT picture asset (nothing reaches learners before review and release). Skips one that exists.
    Returns the asset id, or None when the notes hold too little or Mermaid is not installed."""
    from app import assets, illustrate
    if not available() or maps(db, v, node) or not (src := source(lesson.content)):
        return None
    title = lesson.content.get("title") or node
    content = {"role": "concept_map", "alt": f"Concept map of {title}", "idea": f"Concept map of {title}", "state": "making", "url": None, "model": "Mermaid"}
    a, _ = assets.save(db, v, f"image:{node}:concept:{int(time.time())}", node_id=node, kind="image", origin="program", status="draft", user_id=who,
                       note="concept map made", content=content)
    a.rights = "owned"
    db.flush()
    draw(src, illustrate.OUT / f"{a.id}.png")
    a.content = a.content | {"state": "ready", "url": f"/api/v1/images/{a.id}"}
    db.commit()
    return str(a.id)


def draw(src: str, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    spec = out.with_suffix(".mmd")
    spec.write_text(src)
    subprocess.run(["node", str(HERE / "render.mjs"), str(spec), str(out), str(MERMAID.resolve())], check=True, capture_output=True, timeout=120)
