"""Doubt answering, cheapest first: verified FAQ → scoped search of approved notes and rights-cleared sources → budgeted
grounded AI (only when enabled and the search is inconclusive) → faculty question. Nothing outside the learner's
course release is searched."""
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import gateway, graph
from app.diagnostic import edges
from app.models import Asset, CourseVersion, Faq, SourceDocument, SourcePage

STOP = set("a an the is are was were be to of in on for and or what why how does do did i my me it this that with from by as at can "
           "you your we our when which who whom there their than then so if not no".split())
FAQ_MATCH, NOTES_MATCH, AI_FLOOR = 0.5, 0.5, 0.25
LOCAL_GROUNDED = 0.15  # share of a local model's answer words found in the passages it cites (a fair paraphrase scores 0.2-0.5, an answer from memory ~0)
LOCAL_SHARED = 4  # and at least this many distinct words in common, so two stray matches never pass
CLEARED = ("owned", "licensed", "open")
LESSON_PARTS = ("what", "why", "analogy", "failure_mode", "industry_task", "solution")


def tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[\wఀ-౿]+", s.casefold()) if t not in STOP and len(t) > 1}


def grounded(answer: str, texts: list[str]) -> bool:
    """A small model's answer counts as backed by the passages it cites when enough of its words come from them."""
    joined = " ".join(texts)
    return coverage(answer, joined) >= LOCAL_GROUNDED and len(tokens(answer) & tokens(joined)) >= LOCAL_SHARED


def confidence(answer: str, texts: list[str]) -> float:
    """How much of the answer's wording comes from the notes it cites (0 to 1)."""
    return coverage(answer, " ".join(texts))


def jaccard(a: str, b: str) -> float:
    x, y = tokens(a), tokens(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def coverage(q: str, text: str) -> float:
    x = tokens(q)
    return len(x & tokens(text)) / len(x) if x else 0.0


def faqs(db: Session, vid, node: str | None, language: str, user_id=None) -> list[Faq]:
    """Approved FAQs of this release, plus the asker's own private drafts."""
    rows = db.scalars(select(Faq).where(Faq.version_id == vid, Faq.status != "retired"))
    return [f for f in rows if (f.status == "approved" or (f.owner_id and f.owner_id == user_id))
            and f.language in (language, "en") and (node is None or f.node_id in (None, node))]


def match_faq(db: Session, vid, node, language, q: str) -> tuple[Faq | None, float]:
    best, score = None, 0.0
    for f in faqs(db, vid, node, language):
        if f.status != "approved":
            continue
        s = jaccard(q, f.question) + (0.05 if f.language == language else 0) + (0.05 if f.node_id == node else 0)
        if s > score:
            best, score = f, s
    return (best, score) if score >= FAQ_MATCH else (None, score)


def passages(db: Session, vid, node: str | None, language: str) -> list[dict]:
    """Approved material of this release (the concept and what it builds on first) and rights-cleared source pages."""
    scope = None
    if node:
        scope = {node, *graph.prerequisites(edges(db, vid), node)}
    out = []
    for a in db.scalars(select(Asset).where(Asset.version_id == vid, Asset.status == "approved", Asset.kind.in_(("lesson", "misconception")),
                                            Asset.language.in_((language, "en")))):
        if scope and a.node_id not in scope:
            continue
        c = a.content
        if a.kind == "misconception":
            out.append({"id": f"{a.key}", "text": c.get("text", ""), "label": "Common mistake", "node": a.node_id})
            continue
        for part in LESSON_PARTS:
            if c.get(part):
                label = f"{c.get('title') or a.node_id} · {part.replace('_', ' ')}"
                out.append({"id": f"{a.key}#{part}", "text": str(c[part]), "label": label, "node": a.node_id})
        title = c.get("title") or a.node_id
        for i, t in enumerate(c.get("key_terms") or []):
            if t.get("term") and t.get("meaning"):
                out.append({"id": f"{a.key}#term{i + 1}", "text": f"{t['term']}: {t['meaning']}", "label": f"{title} · key term", "node": a.node_id})
        for i, m in enumerate(c.get("mistakes") or []):
            if m.get("mistake"):
                fix = f" Fix: {m['fix']}" if m.get("fix") else ""
                out.append({"id": f"{a.key}#mistake{i + 1}", "text": m["mistake"] + fix, "label": f"{title} · common mistake", "node": a.node_id})
        for i, r in enumerate(c.get("recap") or []):
            out.append({"id": f"{a.key}#recap{i + 1}", "text": str(r), "label": f"{title} · recap", "node": a.node_id})
        for i, st in enumerate((c.get("worked_example") or {}).get("steps") or []):
            out.append({"id": f"{a.key}#example{i + 1}", "text": f"{st.get('say', '')} {st.get('result', '')}", "label": "Worked example", "node": a.node_id})
    v = db.get(CourseVersion, vid)
    docs = {d.id: d for d in db.scalars(select(SourceDocument).where(SourceDocument.course_id == v.course_id, SourceDocument.rights.in_(CLEARED),
                                                                     SourceDocument.status == "extracted"))}
    if docs:
        for pg in db.scalars(select(SourcePage).where(SourcePage.document_id.in_(docs))):
            text = pg.corrected_text or pg.text
            if text.strip():
                label = f"{docs[pg.document_id].filename} p.{pg.page_no}"
                out.append({"id": f"src:{pg.document_id}:p{pg.page_no}", "text": text[:2000], "label": label, "node": None})
    return out


def rank(q: str, ps: list[dict], node: str | None) -> list[tuple[float, dict]]:
    scored = [(coverage(q, p["text"]) + (0.05 if node and p["node"] == node else 0), p) for p in ps]
    return sorted((x for x in scored if x[0] > 0), key=lambda x: -x[0])


def rank_notes_first(q: str, ps: list[dict], node: str | None, n: int = 4) -> list[tuple[float, dict]]:
    """For a small model: the approved notes decide, so the prompt stays short and on topic. Raw source pages (often long, with page furniture)
    are used only when no approved note matches, and then as short paragraphs, never whole pages."""
    notes = [p for p in ps if not p["id"].startswith("src:")]
    best = rank(q, notes, node)[:n]
    if best and best[0][0] >= AI_FLOOR:
        return best
    chunks = [{**p, "id": f"{p['id']}#{i}", "text": c} for p in ps if p["id"].startswith("src:")
              for i, c in enumerate(x.strip() for x in re.split(r"\n\s*\n|(?<=[.!?])\s{2,}", p["text"]) if len(x.strip()) > 40)]
    return (best + rank(q, chunks, node))[:2] if best else rank(q, chunks, node)[:n]


def answer(db: Session, *, tenant_id, user_id, vid, course_id, node: str | None, language: str, q: str) -> dict:
    """Returns {source, text, citations, faq_id, model_calls, supported, note}."""
    faq, _ = match_faq(db, vid, node, language, q)
    if faq:
        note = None if faq.language == language else "A Telugu answer is not available yet; showing English."
        return {"source": "faq", "text": faq.answer, "citations": faq.citations, "faq_id": str(faq.id), "model_calls": 0, "supported": True, "note": note}
    ranked = rank(q, passages(db, vid, node, language), node)
    best = ranked[0][0] if ranked else 0
    if best >= NOTES_MATCH and len(tokens(q) & tokens(ranked[0][1]["text"])) >= 2:
        top = [p for s, p in ranked[:2] if s >= NOTES_MATCH]
        return {"source": "notes", "text": "\n\n".join(p["text"] for p in top), "model_calls": 0, "supported": True, "faq_id": None,
                "citations": [{"id": p["id"], "label": p["label"]} for p in top], "note": "Found in your approved course material."}
    if best >= AI_FLOOR:
        spans = [{"id": p["id"], "text": p["text"]} for _, p in ranked[:4]]
        labels = {p["id"]: p["label"] for _, p in ranked[:4]}
        try:
            r = gateway.generate(db, tenant_id=tenant_id, template="doubts", purpose="doubt", course_id=course_id, spans=spans,
                                 inputs={"question": q, "language": language, "node": node or ""},
                                 idempotency_key=f"doubt:{user_id}:{uuid.uuid5(uuid.NAMESPACE_URL, q)}", user_id=user_id)
        except gateway.AiUnavailable:
            r = None
        if r is not None:
            d = r.data or {}
            cites = [c for c in d.get("citations", []) if c in labels]
            ok = r.status == "ok" and bool(d.get("supported")) and bool(cites) and not r.issues
            if r.provider == "local":  # a small model may answer from memory and still "cite": keep only what the cited text backs
                cited = [sp["text"] for sp in spans if sp["id"] in cites]
                ok = ok and grounded(d.get("answer", ""), cited)
                gateway.rate(db, r.usage_id, confidence(d.get("answer", ""), cited), not ok)
            if ok:
                f = Faq(tenant_id=tenant_id, version_id=vid, node_id=node, language=language, question=q, answer=d["answer"], origin="generated",
                        status="draft", supported=True, owner_id=user_id, citations=[{"id": c, "label": labels[c]} for c in cites],
                        created_at=datetime.now(UTC))
                db.add(f)
                db.flush()
                return {"source": "ai_draft", "text": d["answer"], "citations": f.citations, "faq_id": str(f.id), "model_calls": 1, "supported": True,
                        "note": "Drafted from your course material and not yet checked by your teacher."}
            return _faculty(1)
    return _faculty(0)


def _faculty(calls: int) -> dict:
    return {"source": "none", "text": "I could not find this in your approved course material, so I have sent your question to your teacher.",
            "citations": [], "faq_id": None, "model_calls": calls, "supported": False, "note": None}


def deidentified(text: str, names: list[str]) -> bool:
    """A question may enter the shared FAQ only without the asker's name, email or roll number."""
    t = text.casefold()
    return not any(n and len(n) > 2 and n.casefold() in t for n in names) and not re.search(r"[\w.+-]+@[\w-]+\.\w+|\b\d{2}[a-z]{2,4}\d{3,}\b", t)


MIN_TRAIN = 300  # approved questions and answers wanted before a fine-tune is worth the time


def local_on(db: Session, tenant_id) -> bool:
    """The small model on this server is set up and AI mode is On. Explain-again and the notes chat use only this, never the paid model."""
    from app import aiconfig
    from app.config import settings
    return bool(settings.local_llm_model) and aiconfig.get(db, tenant_id).mode == "live"


def training_counts(db: Session, vid) -> dict:
    p = pairs(db, vid)
    n = len(p["faq"]) + len(p["notes"])
    return {"faq_pairs": len(p["faq"]), "notes_pairs": len(p["notes"]), "pairs": n, "wanted": MIN_TRAIN, "ready": n >= MIN_TRAIN}


def learning(db: Session, offering_id, vid) -> dict:
    """How the Ask Teacher assistant improves: what it has learned (approved answers), what it is waiting on, the
    questions asked again and again that no approved answer covers yet, and the size of the training set."""
    from app.models import Doubt
    fq = list(db.scalars(select(Faq).where(Faq.version_id == vid, Faq.status != "retired")))
    approved = [f for f in fq if f.status == "approved"]
    ds = list(db.scalars(select(Doubt).where(Doubt.offering_id == offering_id).order_by(Doubt.created_at.desc()).limit(500)))
    asked = [(d, next((m["text"] for m in d.messages if m["role"] == "learner"), "")) for d in ds]
    groups: list[dict] = []
    for d, q in asked:
        if not q or any(f.status == "approved" and jaccard(q, f.question) >= FAQ_MATCH for f in fq):
            continue  # already covered by an approved answer
        g = next((g for g in groups if jaccard(q, g["question"]) >= 0.4), None)
        if g:
            g["count"] += 1
        else:
            groups.append({"question": q, "count": 1, "node_id": d.node_id})
    from app import manner
    from app.models import Enrollment
    ids = list(db.scalars(select(Enrollment.user_id).where(Enrollment.offering_id == offering_id, Enrollment.status == "active")))
    students = manner.class_summary(manner.rows_for(db, vid, user_ids=ids), (datetime.now(UTC) + manner.IST).date())
    return {"students": students, "approved": len(approved), "drafts": sum(f.status == "draft" for f in fq), "doubts": len(ds),
            "waiting": sum(d.status == "awaiting_faculty" for d in ds),
            "weak": [{"id": str(f.id), "question": f.question, "helpful": f.helpful, "not_helpful": f.not_helpful}
                     for f in approved if f.not_helpful > f.helpful],
            "repeated": sorted((g for g in groups if g["count"] >= 2), key=lambda g: -g["count"])[:10],
            "training": training_counts(db, vid)}


SYSTEM_MSG = "Answer the learner's question from the approved course material. Be short and plain. If the material does not cover it, say so."


def notes_pairs(db: Session, vid) -> list[dict]:
    """Question and answer pairs written from approved lessons by fixed templates (no model): what a topic is, why it matters,
    the picture that explains it, the usual mistakes, and each key term. The answer is the lesson's own text."""
    from app.models import KnowledgeNode
    names = {n.external_id: n.name for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == vid))}
    out = []
    for a in db.scalars(select(Asset).where(Asset.version_id == vid, Asset.status == "approved", Asset.kind == "lesson", Asset.language == "en")):
        c, topic = a.content or {}, names.get(a.node_id, a.node_id)
        asks = ((f"What is {topic}?", "what"), (f"Why does {topic} matter?", "why"),
                (f"Is there a picture or analogy that explains {topic}?", "analogy"), (f"What goes wrong when people use {topic}?", "failure_mode"))
        for q, key in asks:
            if isinstance(c.get(key), str) and len(c[key]) > 20:
                out.append({"q": q, "a": c[key], "src": f"lesson:{a.node_id}:{key}"})
        for m in c.get("mistakes") or []:
            if m.get("mistake"):
                fix = f" Fix: {m['fix']}" if m.get("fix") else ""
                out.append({"q": f"What is a common mistake with {topic}?", "a": m["mistake"] + fix, "src": f"lesson:{a.node_id}:mistake"})
        for t in c.get("key_terms") or []:
            if t.get("term") and t.get("meaning"):
                out.append({"q": f"What does {t['term']} mean?", "a": t["meaning"], "src": f"lesson:{a.node_id}:term"})
    return out


def pairs(db: Session, vid) -> dict:
    """Everything a fine-tune would learn from: teacher-approved answers first, then the approved notes."""
    rows = db.scalars(select(Faq).where(Faq.version_id == vid, Faq.status == "approved").order_by(Faq.created_at))
    faq = [{"q": f.question, "a": f.answer, "src": f"faq:{f.origin}"} for f in rows if f.supported or f.origin in ("curated", "faculty")]
    return {"faq": faq, "notes": notes_pairs(db, vid)}


def training_set(db: Session, vid, split: str | None = None) -> str:
    """Chat-style JSONL. split=valid is every 10th pair (held out to compare a tuned model); train is the rest; none is everything."""
    import json
    every = [*pairs(db, vid)["faq"], *pairs(db, vid)["notes"]]
    rows = [r for i, r in enumerate(every) if split is None or (i % 10 == 9) == (split == "valid")]
    return "".join(json.dumps({"messages": [{"role": "system", "content": SYSTEM_MSG}, {"role": "user", "content": r["q"]},
                                            {"role": "assistant", "content": r["a"]}]}, ensure_ascii=False) + "\n" for r in rows)
