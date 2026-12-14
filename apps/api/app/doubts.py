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
CLEARED = ("owned", "licensed", "open")
LESSON_PARTS = ("what", "why", "analogy", "failure_mode", "industry_task", "solution")


def tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[\wఀ-౿]+", s.casefold()) if t not in STOP and len(t) > 1}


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
