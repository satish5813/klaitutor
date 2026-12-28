"""Step 18: "I didn't understand" and method feedback. Suggestions come from the deterministic policy."""
import re
from typing import Literal
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import doubts, gateway, learner, personal, rules
from app.config import settings
from app.diagnostic import names_for
from app.db import get_db
from app.errors import ApiError
from app.models import Asset, Attempt, Item, MethodFeedback
from app.routes.study import _node, learner_version
from app.security import Principal, current_principal, load_offering

router = APIRouter(tags=["adaptive"])
WHY = {
    "row_simulation": "Matching the rows yourself shows exactly which rows a join keeps, drops or repeats.",
    "count_table": "Filling a small count table makes the right denominator visible.",
    "trace": "Watching each step shows where the result changes.",
    "flashcards": "Short cards fix the key words before you apply them.",
    "case": "A realistic case shows why it matters and where it goes wrong.",
    "story": "A short story gives the idea a memorable shape.",
    "mindmap": "A map shows how the pieces connect.",
    "whiteboard": "A worked whiteboard walks through the fix line by line.",
    "roleplay": "Explaining it to someone else shows what you really know.",
    "application_sim": "Building the real output on sample data is the closest thing to the job.",
    "printable": "A one-page summary you can keep beside you.",
}


class ExplainIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(max_length=80)
    quote: str | None = Field(None, max_length=300)  # the part they did not understand


class HelpIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(max_length=80)
    format: str | None = Field(None, max_length=60)


class FeedbackIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(max_length=80)
    method: str = Field(max_length=40)
    outcome: str = Field(pattern="^(opened|helped|not_helped|dismissed)$")
    decision_id: uuid.UUID | None = None


def controlled_in_progress(db: Session, user_id, offering_id) -> bool:
    return db.scalar(select(Attempt.id).where(Attempt.user_id == user_id, Attempt.offering_id == offering_id, Attempt.kind == "exam",
                                              Attempt.status == "in_progress")) is not None


def suggestion(db: Session, vid, node: str, out: dict, tags: list[str]) -> dict:
    """Turn a policy output into the dialog: exact reason, primary option, alternatives, quick options and stay."""
    assets = list(db.scalars(select(Asset).where(Asset.version_id == vid, Asset.node_id == node, Asset.status == "approved")))
    alts = {a.method: a for a in assets if a.kind == "alternative"}
    misc = {a.content.get("id"): a.content.get("text") for a in assets if a.kind == "misconception"}
    lessons = {(a.level, a.language): a for a in assets if a.kind == "lesson"}
    primary = alts.get(out.get("method") or "")
    pattern = next((misc[t] for t in tags if t in misc), None)

    def opt(a):
        return {"method": a.method, "title": a.content.get("title", a.method), "duration_min": a.content.get("duration_min"), "asset_id": str(a.id)}
    skip = {out.get("method"), *out.get("avoid", [])}
    others = [opt(a) for m, a in sorted(alts.items()) if m not in skip][:3]
    reason = " ".join(x for x in [
        f"Your recent answers look like this common slip: {pattern.rstrip('.')}." if pattern else None,
        {"help_requested": "You asked for another way in.", "two_errors": "Two misses in a row on this idea.",
         "three_errors": "Three misses in a row usually point to an earlier idea, so a quick check on it comes next.",
         "prerequisite_gap": "Your answers show a gap in something this builds on; fixing that first will make this easier.",
         "repeated_remediation": "Two different approaches have not settled it yet. Your teacher can help; practice stays open."}.get(out["reason"]),
        WHY.get(primary.method) if primary else None,
        f"It takes about {primary.content.get('duration_min')} minutes." if primary and primary.content.get("duration_min") else None,
    ] if x)
    has_items = db.scalar(select(Item.id).where(Item.version_id == vid, Item.knowledge_ids.contains([node]), Item.status == "approved",
                                                Item.mode.in_(("practice", "both")))) is not None
    std = lessons.get(("standard", "en"))
    has_te = any(lang == "te" for _, lang in lessons)
    has_example = bool(std and std.content.get("worked_example"))
    simpler = ("foundation", "en") in lessons
    quick = [{"key": k, "available": ok, "reason": None if ok else why} for k, ok, why in [
        ("simpler", simpler, "No simpler notes yet"), ("example", has_example, "No worked example yet"),
        ("telugu", has_te, "Telugu notes are not approved yet"), ("slower", True, None), ("doubt", True, None),
        ("check", has_items, "No practice questions yet")]]
    target_name = names_for(db, vid).get(out.get("target") or node)
    return {"node": node, "target_name": target_name, "action": out["action"], "reason_code": out["reason"],
            "reason": reason or "Here are other ways to learn this.",
            "primary": opt(primary) if primary else None, "alternatives": others, "quick": quick, "decision_id": out.get("decision_id"),
            "target": out.get("target"), "stay": True}


@router.post("/me/help")
def help_me(body: HelpIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    if load_offering(db, p, body.offering_id)[1] is None:
        raise ApiError(403, "learners_only", "Only enrolled learners get tutoring suggestions")
    off, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    if controlled_in_progress(db, p.id, off.id):
        return {"hold": True, "reason": "Help is paused while a controlled test is open. It will be back after you submit."}
    out = rules.evaluate(db, p.tenant_id, p.id, vid, body.node_id, now=datetime.now(UTC), help=True)
    inp, _ = rules.gather(db, p.id, vid, body.node_id, now=datetime.now(UTC))
    out["avoid"] = [inp["last_method"], *inp["unhelpful_methods"]]
    db.commit()
    return {"hold": False, "explain": local_explain_on(db, p)} | suggestion(db, vid, body.node_id, out, inp["recent_tags"])


def local_explain_on(db: Session, p: Principal) -> bool:
    """The small model on this server can explain a part again. Never the paid model: no spend without a decision."""
    return doubts.local_on(db, p.tenant_id)


@router.post("/me/explain")
def explain_again(body: ExplainIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """"I did not understand": the local model explains the topic, or the marked part, another way, from this release's approved notes
    only. A private, unsaved draft; if it is not backed by the notes the learner is told to use the other options. It never picks what
    to do next and never touches a mark."""
    if load_offering(db, p, body.offering_id)[1] is None:
        raise ApiError(403, "learners_only", "Only enrolled learners get explanations")
    off, vid = learner_version(db, p, body.offering_id)
    node = _node(db, vid, body.node_id)
    if controlled_in_progress(db, p.id, off.id):
        return {"hold": True, "reason": "Help is paused while a controlled test is open."}
    if not local_explain_on(db, p):
        return {"available": False}
    got = local_answer(db, p, off, vid, body.node_id, f"Explain this again in simpler words, with a different small example: {body.quote or node.name}",
                       body.quote or node.name)
    got.pop("notes", None)
    db.commit()
    return {"available": True} | got


NOTE = "Written by the SLM (small language model) running on this server, from your approved notes. Your teacher has not checked it."


def local_answer(db: Session, p: Principal, off, vid, node_id: str, ask: str, find: str, pin: tuple[str, ...] = ()) -> dict:
    """One grounded answer from the local model: passages of this topic (and what it builds on) ranked by `find`, an answer that must cite
    passages that exist and be backed by them. Returns {ok: False} when the notes do not cover it. Never the paid model, never saved."""
    every = doubts.passages(db, vid, node_id, "en")
    ranked = doubts.rank_notes_first(find, every, node_id)
    if pin:  # "give me an example / explain simply": the topic's own explanation, analogy and example must be in front of the model
        have = {x["id"] for _, x in ranked}
        ranked += [(0.0, x) for x in every if x["node"] == node_id and x["id"] not in have and x["id"].rsplit("#", 1)[-1].startswith(pin)][:3]
    if not ranked:
        return {"ok": False}
    spans = [{"id": x["id"], "text": x["text"]} for _, x in ranked]
    labels = {x["id"]: x["label"] for _, x in ranked}
    strong = ranked[0][0] >= doubts.AI_FLOOR or bool(pin)  # the notes clearly match, or the learner asked for this topic's own example or simpler words
    for k in range(2 if strong else 1):  # a small model sometimes refuses what the notes cover, or answers from memory; ask once more, a little looser
        try:
            r = gateway.generate(db, tenant_id=p.tenant_id, template="doubts", purpose="explain", course_id=off.course_id, spans=spans, user_id=p.id,
                                 inputs={"question": ask, "language": "en", "node": node_id, "tutoring": learner.tutor_note(db, p.id, vid, node_id)},
                                 temperature=0.6 if k else None)
        except gateway.AiUnavailable:
            return {"ok": False}
        d = r.data or {}
        cites = [c for c in d.get("citations", []) if c in labels]
        cited = [x["text"] for x in spans if x["id"] in cites]
        ok = r.status == "ok" and bool(d.get("supported")) and bool(cites) and not r.issues and coverage_ok(d.get("answer", ""), cited)
        gateway.rate(db, r.usage_id, doubts.confidence(d.get("answer", ""), cited), not ok)
        if ok:
            break
    if not ok:
        near = [x for _, x in ranked if x["node"] == node_id][:2] if pin else [x for _, x in ranked][:2]
        return {"ok": False, "notes": near if strong else []}
    return {"ok": True, "answer": d["answer"], "worked_example": d.get("worked_example", ""), "check_question": d.get("check_question", ""),
            "citations": [labels[c] for c in cites], "note": NOTE, "model": settings.local_llm_model}


FOLLOW_UP = re.compile(r"\b(it|that|this|these|those|more|another|again|example|simpler?|please)\b", re.I)
TRAPS = re.compile(r"mistake|trap|avoid|go(es)? wrong|common error|slip", re.I)
EASY = re.compile(r"example|case|story|simple|easy|explain|analog|beginner|samajh|artham", re.I)


class Turn(BaseModel):
    role: str = Field(pattern="^(user|bot)$")
    text: str = Field(max_length=600)


class ChatIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(max_length=80)
    message: str = Field(min_length=2, max_length=400)
    history: list[Turn] = Field(default_factory=list, max_length=6)
    lang: Literal["en", "hi", "te"] = "en"  # the language the learner spoke or typed; the answer is always English


@router.post("/me/chat")
def chat(body: ChatIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The chatbot beside the notes: the local model answers from this topic's approved notes. Kept only in the learner's browser; not a doubt,
    not sent to a teacher, never the paid model. If the notes do not cover it the learner is pointed to Ask Teacher."""
    if load_offering(db, p, body.offering_id)[1] is None:
        raise ApiError(403, "learners_only", "Only enrolled learners can chat")
    off, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    if controlled_in_progress(db, p.id, off.id):
        return {"hold": True, "reason": "Chat is paused while a controlled test is open."}
    if not local_explain_on(db, p):
        return {"available": False}
    message = body.message
    if body.lang != "en":  # Telugu or Hindi: the small model first turns the question into English, so the notes can be searched and the answer is English
        message = to_english(db, p, off, body.message, body.lang)
        if not message:
            db.commit()
            return {"available": True, "ok": False, "unclear": True}
    earlier = [t.text for t in body.history if t.role == "user"][-1:]
    follow_up = len(message.split()) <= 4 or FOLLOW_UP.search(message)  # "simple example please", "why is that?"; not a new question
    find = f"{earlier[0]} {message}" if earlier and follow_up else message
    recent = " | ".join(f"{'Learner' if t.role == 'user' else 'You'}: {t.text}" for t in body.history[-4:])
    prior = f"Earlier in this chat: {recent}. Do not repeat your earlier answers. " if recent else ""
    ask = (f"{prior}You are a patient tutor. Answer the learner's question in the answer field, in two or three sentences of easy everyday words, "
           "using only the facts in the passages. If they ask for an example or a case study, put a small concrete example in the worked_example "
           "field: two to four short steps that use the scenario or the analogy from the passages. "
           f"Learner's question: {message}")
    pin = ("analogy", "why", "what", "example") if EASY.search(message) else ("mistake", "recap") if TRAPS.search(message) else ()
    got = local_answer(db, p, off, vid, body.node_id, ask, find, pin)
    if not got["ok"] and got.get("notes"):  # the model could not give a safe answer, but the notes clearly cover this: show their own words, not a dead end
        got = {"ok": True, "answer": whole_sentences([x["text"] for x in got["notes"]]), "citations": [x["label"] for x in got["notes"]], "verbatim": True,
               "note": "The SLM could not write a safe answer this time, so these are your notes' own words for this topic."}
    got.pop("notes", None)
    got.pop("check_question", None)  # a quiz line after every reply is noise in a chat
    if len(got.get("worked_example", "")) > 600:
        got["worked_example"] = ""
    if got.get("worked_example"):
        got["note"] = got["note"] + " The example is an illustration written by the SLM, not text from your notes."
    personal.keep(db, p, vid, body.node_id, message, got, learner.tutor_note(db, p.id, vid, body.node_id))
    db.commit()
    return {"available": True} | got | ({"heard": message} if body.lang != "en" else {})


def to_english(db: Session, p: Principal, off, text: str, lang: str) -> str | None:
    """The question in English by the local model (free, on this server), or None when it could not be turned into a plain English question."""
    name = {"hi": "Hindi", "te": "Telugu"}[lang]
    ask = f"{text.strip(' .?!।')}? (English translation, a full English sentence, not {name})"  # unmarked or bare, the small model tends to copy the text back
    for k in range(2):  # Telugu with English technical words sometimes comes back unchanged; ask once more, a little looser
        try:
            r = gateway.generate(db, tenant_id=p.tenant_id, template="translate", purpose="translate", course_id=off.course_id, spans=[], user_id=p.id,
                                 inputs={"language": name, "question": ask}, temperature=0.5 if k else None)
        except gateway.AiUnavailable:
            return None
        out = ((r.data or {}).get("english") or "").strip() if r.status == "ok" and not r.issues else ""
        if len(out) >= 4 and not re.search("[\u0900-\u0dff]", out):  # a reply still in Hindi or Telugu script is not a translation
            return out[:300]
    return None


def whole_sentences(texts: list[str], limit: int = 520) -> str:
    """Passages joined, ended at a full sentence inside the limit (never mid-word). A first passage longer than the limit is cut at its last full sentence."""
    out = ""
    for t in texts:
        t = re.sub(r"\b(e\.g|i\.e|vs|etc)\.", lambda m: m.group(1).replace(".", "\u2024") + "\u2024", t.strip())  # "e.g." is not a sentence end
        for sent in re.findall(r"[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$", t):
            sent = sent.replace("\u2024", ".")
            sent = sent if sent.endswith(" ") else sent + " "
            if len(out) + len(sent) > limit and out:
                return out.strip()
            out += sent if len(out) + len(sent) <= limit else sent[:limit].rsplit(" ", 1)[0] + "…"
    return out.strip()


def coverage_ok(answer: str, texts: list[str]) -> bool:
    return doubts.grounded(answer, texts)


@router.post("/me/method-feedback")
def method_feedback(body: FeedbackIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    if load_offering(db, p, body.offering_id)[1] is None:
        raise ApiError(403, "learners_only", "Only enrolled learners give method feedback")
    _, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    ok = db.scalar(select(Asset.id).where(Asset.version_id == vid, Asset.node_id == body.node_id, Asset.kind == "alternative",
                                          Asset.method == body.method, Asset.status == "approved"))
    if ok is None and body.method not in ("simpler", "example", "telugu", "slower", "doubt", "check"):
        raise ApiError(422, "unknown_method", "That way of learning is not available for this concept")
    db.add(MethodFeedback(tenant_id=p.tenant_id, user_id=p.id, version_id=vid, node_id=body.node_id, method=body.method, outcome=body.outcome,
                          decision_id=body.decision_id, created_at=datetime.now(UTC)))
    db.commit()
    return {"saved": True}


class ConsentIn(BaseModel):
    consent: bool


@router.get("/me/personal-model")
def personal_state(db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    return personal.state(db, p.id)


@router.put("/me/personal-model")
def personal_consent(body: ConsentIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    if body.consent and not personal.enabled():
        raise ApiError(409, "not_enabled", "Personal tutor models are not switched on for this server")
    out = personal.set_consent(db, p, body.consent)
    db.commit()
    return out
