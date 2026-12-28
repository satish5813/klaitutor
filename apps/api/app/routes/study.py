"""Step 12: learner-facing material per concept, retained positions and flashcard spaced review. No model calls."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import doubts, runner, slides
from app.manner import ist_date
from app.config import settings
from app.db import get_db
from app.errors import ApiError, not_found
from app.models import Asset, Blueprint, CourseVersion, KnowledgeNode, LearnerPosition, Offering, Response
from app.security import Principal, current_principal, load_offering

router = APIRouter(tags=["study"])
# hands-on first, then guided, then narrative, then reference
METHOD_ORDER = ["row_simulation", "count_table", "trace", "application_sim", "flashcards", "whiteboard", "case", "mindmap", "story", "roleplay", "printable"]
LEITNER_DAYS = [0, 1, 3, 7, 14, 30]  # box -> days until the card is due again
NOT_A_FORMAT = ("map", "pins", "unclear")  # saved with positions, but not a way of learning to resume


def demo_media(db: Session, v: CourseVersion) -> dict[str, dict[str, int]]:
    """Per topic, how many approved generated videos and pictures a demo release carries, so a presenter can spot them. Empty for real releases."""
    found: dict[str, dict[str, int]] = {}
    if not v.is_demo:
        return found
    for nid, kind, k in db.execute(select(Asset.node_id, Asset.kind, func.count()).where(
            Asset.version_id == v.id, Asset.status == "approved", Asset.kind.in_(("video", "image")), Asset.origin.in_(("ai", "program"))
    ).group_by(Asset.node_id, Asset.kind)):
        found.setdefault(nid, {})["videos" if kind == "video" else "pictures"] = k
    return found


def learner_version(db: Session, p: Principal, offering_id: uuid.UUID) -> tuple[Offering, uuid.UUID]:
    off, enr = load_offering(db, p, offering_id)
    vid = (enr.version_id if enr else None) or off.current_version_id
    if vid is None:
        raise ApiError(409, "no_release", "This course has no published release yet")
    return off, vid


def _node(db: Session, vid, node_id: str) -> KnowledgeNode:
    n = db.scalar(select(KnowledgeNode).where(KnowledgeNode.version_id == vid, KnowledgeNode.external_id == node_id))
    if n is None:
        raise not_found("concept")
    return n


def _public(content: dict) -> dict:
    """Learner view: drop authoring checks and expected answers. Interactive checks are recomputed from the activity data."""
    out = {k: v for k, v in content.items() if k not in ("checks", "check", "source_excerpts", "issues", "reason", "skeleton", "draft")}
    if isinstance(out.get("data"), dict):
        out["data"] = {k: v for k, v in out["data"].items() if not k.startswith("expected")}
    return out


@router.get("/nodes/{node_id}/assets")
def node_assets(node_id: str, offering_id: uuid.UUID, language: str = "en", db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    off, vid = learner_version(db, p, offering_id)
    node = _node(db, vid, node_id)
    rows = list(db.scalars(select(Asset).where(Asset.version_id == vid, Asset.node_id == node_id, Asset.status == "approved")))
    lessons = sorted((a for a in rows if a.kind == "lesson"), key=lambda a: (a.language != language, ["foundation", "standard", "advanced"].index(a.level)
                                                                              if a.level in ("foundation", "standard", "advanced") else 9))
    deck_lang = language if any(a.kind == "slide" and a.language == language for a in rows) else "en"
    deck = sorted((a for a in rows if a.kind == "slide" and a.language == deck_lang), key=lambda a: a.content.get("n", 0))
    tts = {k: a.content.get("script", "") for a in rows if a.kind == "tts_script" for k in a.depends_on}
    alts = sorted((a for a in rows if a.kind == "alternative"),
                  key=lambda a: METHOD_ORDER.index(a.method) if a.method in METHOD_ORDER else 99)
    from app import gaps
    from app.models import Item
    from app.routes.studio import _media
    media = _media(db, vid)  # approved pictures a slide may carry
    ex = gaps.worked_examples(list(db.scalars(select(Item).where(Item.version_id == vid, Item.status == "approved", Item.knowledge_ids.contains([node_id])))))
    examples = [{"stage": st, "question": it.stem.get("text", ""), "options": it.stem.get("options", []), "key": (it.scoring or {}).get("key", []),
                 "solution": (it.scoring or {}).get("solution", ""), "why_wrong": (it.scoring or {}).get("why_wrong", {}), "hint": (it.hints or [None])[0]}
                for st, it in ex.items()]  # worked examples, never used in practice or tests (gaps.example_ids)
    return {
        "examples": examples,
        "node": {"id": node.external_id, "name": node.name, "name_te": node.name_te, "kind": node.kind,
                 "week": (node.attrs or {}).get("week"), "co": (node.attrs or {}).get("co")},
        "offering": {"id": str(off.id), "title": off.title}, "version_id": str(vid), "is_demo": db.get(CourseVersion, vid).is_demo,
        "chat": doubts.local_on(db, p.tenant_id),
        "lessons": [{"id": str(a.id), "level": a.level, "language": a.language, "content": _public(a.content)} for a in lessons],
        "slides": {"language": deck_lang, "fallback": deck_lang != language,
                   "items": [{"id": str(a.id), "n": a.content.get("n"), "title": a.content.get("title", ""),
                              "family": a.content.get("layoutId"), "elements": slides.layout(a.content, media)["elements"],
                              "notes": a.content.get("speakerNotes", ""), "tts": tts.get(a.key, a.content.get("speakerNotes", ""))} for a in deck]},
        "alternatives": [{"id": str(a.id), "method": a.method, "content": _public(a.content)} for a in alts],
        "pictures": [{"id": str(a.id), "url": a.content["url"], "alt": a.content.get("alt", ""), "ai": a.origin == "ai",
                      "diagram": a.content.get("role") == "concept_map"} for a in rows
                     if a.kind == "image" and a.content.get("url") and a.content.get("state", "ready") == "ready"],
        "mindmap": next((_public(a.content) for a in rows if a.kind == "mindmap" and (a.content.get("branches") or None)), None),
        "videos": [{"id": str(a.id)} | {k: a.content.get(k) for k in ("title", "url", "start", "end", "note", "provider", "embed", "ai", "seconds")}
                   for a in sorted((a for a in rows if a.kind == "video"), key=lambda a: a.updated_at or datetime.min.replace(tzinfo=UTC))],
    }


class PositionIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(min_length=1, max_length=80)
    format: str = Field(min_length=1, max_length=60, pattern=r"^[a-z_]+(:[A-Za-z0-9_.:-]+)?$")
    position: dict


@router.put("/position")
def put_position(body: PositionIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    _, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    if len(str(body.position)) > 4000:
        raise ApiError(422, "position_too_large", "Position must be small")
    row = db.scalar(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                  LearnerPosition.node_id == body.node_id, LearnerPosition.format == body.format))
    if row is None:
        row = LearnerPosition(tenant_id=p.tenant_id, user_id=p.id, version_id=vid, node_id=body.node_id, format=body.format)
        db.add(row)
    row.position, row.updated_at = body.position, datetime.now(UTC)
    db.commit()
    return {"format": row.format, "position": row.position, "updated_at": row.updated_at.isoformat()}


@router.get("/position")
def get_position(offering_id: uuid.UUID, node_id: str, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    _, vid = learner_version(db, p, offering_id)
    rows = list(db.scalars(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                         LearnerPosition.node_id == node_id)))
    last = max((r for r in rows if r.format not in NOT_A_FORMAT), key=lambda r: r.updated_at or datetime.min.replace(tzinfo=UTC), default=None)
    return {"last_format": last.format if last else None, "formats": {r.format: r.position for r in rows}}


class ReviewIn(BaseModel):
    offering_id: uuid.UUID
    asset_id: uuid.UUID
    card: int = Field(ge=0, le=500)
    grade: str = Field(pattern="^(again|good|easy)$")


@router.post("/flashcards/review")
def review_card(body: ReviewIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Leitner boxes: again → box 0 (due now), good → +1 box, easy → +2 boxes."""
    _, vid = learner_version(db, p, body.offering_id)
    a = db.get(Asset, body.asset_id)
    if not a or a.version_id != vid or a.status != "approved" or a.method != "flashcards":
        raise not_found("flashcards")
    if body.card >= len(a.content.get("cards", [])):
        raise ApiError(422, "unknown_card", "No such card")
    fmt = f"flashcards:{a.key}"
    row = db.scalar(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                  LearnerPosition.node_id == a.node_id, LearnerPosition.format == fmt))
    if row is None:
        row = LearnerPosition(tenant_id=p.tenant_id, user_id=p.id, version_id=vid, node_id=a.node_id, format=fmt, position={})
        db.add(row)
    boxes = dict(row.position.get("boxes", {}))
    box = {"again": 0, "good": boxes.get(str(body.card), {}).get("box", 0) + 1, "easy": boxes.get(str(body.card), {}).get("box", 0) + 2}[body.grade]
    box = min(box, len(LEITNER_DAYS) - 1)
    now = datetime.now(UTC)
    boxes[str(body.card)] = {"box": box, "due": (now + timedelta(days=LEITNER_DAYS[box])).isoformat()}
    row.position, row.updated_at = {**row.position, "boxes": boxes}, now
    db.commit()
    due = sorted(i for i in range(len(a.content["cards"])) if str(i) not in boxes or boxes[str(i)]["due"] <= now.isoformat())
    return {"card": body.card, "box": box, "due": boxes[str(body.card)]["due"], "due_now": due, "deck": _deck(db, p, vid, a)}


def _deck(db: Session, p: Principal, vid, a: Asset) -> dict:
    """Cards per Leitner box (0 = new or due now) and how many are due: the deck at a glance."""
    row = db.scalar(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                  LearnerPosition.node_id == a.node_id, LearnerPosition.format == f"flashcards:{a.key}"))
    boxes = (row.position.get("boxes", {}) if row else {})
    now, n = datetime.now(UTC).isoformat(), len(a.content.get("cards", []))
    per = [0] * len(LEITNER_DAYS)
    for i in range(n):
        b = boxes.get(str(i))
        per[b["box"] if b and b["due"] > now else 0] += 1
    return {"cards": n, "boxes": per, "due": per[0], "learned": sum(per[3:])}


@router.get("/flashcards/state")
def card_state(offering_id: uuid.UUID, asset_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    _, vid = learner_version(db, p, offering_id)
    a = db.get(Asset, asset_id)
    if not a or a.version_id != vid or a.status != "approved" or a.method != "flashcards":
        raise not_found("flashcards")
    return _deck(db, p, vid, a)


class MistakesIn(BaseModel):
    offering_id: uuid.UUID


@router.get("/me/manner")
def my_manner(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """How you answer, from your own practice and quiz answers (manner-v1): counts and plain suggestions, nothing guessed."""
    from app import manner
    _, vid = learner_version(db, p, offering_id)
    return manner.summarize(manner.rows_for(db, vid, user_id=p.id).get(p.id, []), (datetime.now(UTC) + IST).date())


@router.post("/me/mistakes")
def my_mistakes(body: MistakesIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """What your wrong answers show. Fixed rules always; the small local model (never the paid one) adds a plain-words description when it is on.
    Private to the learner: not shown to teachers, no marks, no effect on what you are given next."""
    from app import gateway, mistakes
    off, vid = learner_version(db, p, body.offering_id)
    ev = mistakes.evidence(db, vid, p.id)
    if len(ev) < mistakes.MIN_WRONG:
        return {"enough": False, "wrong": len(ev), "need": mistakes.MIN_WRONG}
    slips = {a.content.get("id"): a.content.get("text") for a in db.scalars(select(Asset).where(Asset.version_id == vid, Asset.kind == "misconception"))}
    out = {"enough": True, "wrong": len(ev), "rules": mistakes.rules(ev, slips), "slm": None, "model": None}
    if doubts.local_on(db, p.tenant_id):
        spans = [{"id": e["id"], "text": e["text"]} for e in ev]
        try:
            r = gateway.generate(db, tenant_id=p.tenant_id, template="mistakes", purpose="mistakes", course_id=off.course_id, spans=spans, user_id=p.id,
                                 inputs={"learner": "this learner", "answers": len(ev)})
        except gateway.AiUnavailable:
            r = None
        d = (r.data or {}) if r is not None and r.status == "ok" and not r.issues else {}
        ids = {s["id"] for s in spans}
        pats = [x for x in d.get("patterns", []) if isinstance(x, dict) and x.get("what") and x.get("tip") and set(x.get("citations") or []) & ids]
        if r is not None and r.provider == "local":
            gateway.rate(db, r.usage_id, len(pats) / max(1, len(d.get("patterns", []))) if d else 0.0, not (d.get("summary") and pats))
        if d.get("summary") and pats:
            out["slm"] = {"summary": d["summary"], "patterns": [{"what": x["what"], "why": x.get("why", ""), "tip": x["tip"],
                                                                   "answers": sorted(set(x["citations"]) & ids)} for x in pats[:3]]}
            out["model"] = settings.local_llm_model
        db.commit()
    return out


class SqlTry(BaseModel):
    offering_id: uuid.UUID
    asset_id: uuid.UUID
    query: str = Field(min_length=1, max_length=2000)


@router.post("/activities/sql")
def try_sql(body: SqlTry, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Run a learner's query against an activity's disposable fixture. Read-only; nothing is stored or graded."""
    _, vid = learner_version(db, p, body.offering_id)
    a = db.get(Asset, body.asset_id)
    check = (a.content.get("check") if a else None) or {}
    if not a or a.version_id != vid or a.status != "approved" or not check.get("setup"):
        raise not_found("activity")
    try:
        r = runner.sql(check["setup"], body.query)
    except runner.RunnerUnavailable as e:
        raise ApiError(503, "runner_unavailable", str(e))
    if not r["ok"]:  # query errors are feedback for the learner
        return {"ok": False, "error": r.get("error", "The query could not be run."), "rows": []}
    got = r["rows"]
    exp = check.get("expect_rows")
    return {"ok": True, "rows": got[:50], "matches": None if exp is None else sorted(map(repr, got)) == sorted(map(repr, exp))}


class MarkIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(min_length=1, max_length=80)
    mark: str = Field(pattern="^(read|doubt|example)$")
    on: bool


@router.get("/me/topic-marks")
def topic_marks(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The learner's own flags per topic. Nobody else can read them one by one."""
    from app import topicview
    _, vid = learner_version(db, p, offering_id)
    return topicview.marks_of(db, p.id, vid)


@router.put("/me/topic-marks")
def set_topic_mark(body: MarkIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    from app import topicview
    _, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    marks = topicview.toggle(db, p.tenant_id, p.id, vid, body.node_id, body.mark, body.on, datetime.now(UTC))
    db.commit()
    return {"node_id": body.node_id, "marks": marks}


class TopicIn(BaseModel):
    offering_id: uuid.UUID
    node_id: str = Field(min_length=1, max_length=80)
    describe: bool = False


@router.post("/me/topic-view")
def topic_view(body: TopicIn, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """Where the learner stands on one topic and which prerequisite topics to look at first: fixed rules. With describe=true the local model also puts the
    same facts into words (never a mark, never mastery, never the next step)."""
    from app import gateway, topicview
    off, vid = learner_version(db, p, body.offering_id)
    _node(db, vid, body.node_id)
    out = topicview.facts(db, off, vid, p.id, body.node_id) | {"slm": None, "model": None}
    if body.describe and doubts.local_on(db, p.tenant_id):
        spans = topicview.lines(db, vid, p.id, out)
        for k in range(2):  # the small model sometimes judges or invents; the second try is a little looser
            try:
                r = gateway.generate(db, tenant_id=p.tenant_id, template="topic_view", purpose="topic_view", course_id=off.course_id, spans=spans,
                                     user_id=p.id, inputs={"learner": "this learner", "topic": out["name"]}, temperature=0.5 if k else None)
            except gateway.AiUnavailable:
                break
            d = (r.data or {}) if r.status == "ok" and not r.issues else {}
            good = bool(d.get("summary")) and bool(set(d.get("citations") or []) & {s["id"] for s in spans}) and topicview.backed(d["summary"], spans)
            if r.provider == "local":
                gateway.rate(db, r.usage_id, 1.0 if good else 0.0, not good)
            if good:
                out["slm"], out["model"] = d["summary"], settings.local_llm_model
                break
        db.commit()
    return out


@router.get("/me/home")
def my_home(offering_id: uuid.UUID, db: Session = Depends(get_db), p: Principal = Depends(current_principal)):
    """The learner's home for one course: where they left off, the next topic in syllabus order, and every week's topics with their
    latest practice result (same rules as the staff report, perf-v1). Fixed rules; no model call."""
    from app import coursemap, performance
    from app.models import Course, KnowledgeState
    off, vid = learner_version(db, p, offering_id)
    v = db.get(CourseVersion, vid)
    cm = coursemap.build(db, v)
    rows, names = performance.practice_rows(db, off.id, {vid}, [p.id])
    practised = {t["node"]: t for t in performance.build({p.id: ""}, rows, names)["learners"][0]["topics"]}
    pos = list(db.scalars(select(LearnerPosition).where(LearnerPosition.user_id == p.id, LearnerPosition.version_id == vid,
                                                        LearnerPosition.format.not_in(NOT_A_FORMAT))
                          .order_by(LearnerPosition.updated_at.desc())))
    opened = {x.node_id for x in pos}
    dm = demo_media(db, v)
    weeks = []
    for m in cm["modules"]:
        for w in m["weeks"]:
            topics = [{"node": t["id"], "name": t["name"], "co": t["co"],
                       "status": practised[t["id"]]["status"] if t["id"] in practised else "opened" if t["id"] in opened else "not_started",
                       "passed": practised.get(t["id"], {}).get("passed", 0), "stopped_at": practised.get(t["id"], {}).get("stopped_at"),
                       "demo_media": dm.get(t["id"])}
                      for t in w["topics"] if t["kind"] == "concept"]
            if topics:
                weeks.append({"id": w["id"], "name": w["name"], "module": m["name"], "topics": topics})
    order = [t for w in weeks for t in w["topics"]]
    where = {t["node"]: (w["name"], t) for w in weeks for t in w["topics"]}
    from app.models import Attempt
    last = next((x for x in pos if x.node_id in where), None)
    att = db.scalar(select(Attempt).where(Attempt.user_id == p.id, Attempt.offering_id == off.id, Attempt.kind == "practice",
                                          Attempt.target_node.in_(list(where))).order_by(Attempt.updated_at.desc()))
    # the more recent of: the last material opened, the last practice
    node, fmt = ((att.target_node, "check") if att and (not last or att.updated_at > last.updated_at) else
                 (last.node_id, last.format.split(":")[0]) if last else (None, None))
    cont = {"node": node, "name": where[node][1]["name"], "week": where[node][0], "format": fmt, "status": where[node][1]["status"]} if node else None
    nxt = next((t for t in order if t["status"] in ("not_started", "opened") and (not cont or t["node"] != cont["node"])), None)
    states = list(db.scalars(select(KnowledgeState).where(KnowledgeState.user_id == p.id, KnowledgeState.version_id == vid)))
    now = datetime.now(UTC)
    course = db.get(Course, off.course_id)
    count = {k: sum(t["status"] == k for t in order) for k in ("strong", "developing", "weak", "opened", "not_started")}
    return {"offering": {"id": str(off.id), "title": off.title}, "course": {"code": course.code, "title": course.title}, "is_demo": bool(v.is_demo),
            "continue": cont, "next": nxt and {**nxt, "week": where[nxt["node"]][0]}, "weeks": weeks, "counts": count | {"total": len(order)},
            "due": sum(1 for s in states if s.status == "verified" and s.revision_due_at and s.revision_due_at <= now),
            "activity": activity(db, p.id, vid, now), "game": game_state(db, p.id, vid, off.id, weeks, now)}


IST = timedelta(hours=5, minutes=30)


def streak(days: set, today) -> int:
    """Days in a row with at least one answer, ending today (or yesterday, so a streak is not lost before today's practice)."""
    d = today if today in days else today - timedelta(days=1)
    n = 0
    while d in days:
        n, d = n + 1, d - timedelta(days=1)
    return n


def game_state(db: Session, user_id, vid, offering_id, weeks: list[dict], now: datetime) -> dict:
    """XP, level, badges and today's quest, from real answers and the practice ladder (game-v1). Timed-test answers are left out."""
    from app import game
    from app.models import Attempt
    since = now - timedelta(days=60)
    rows = list(db.execute(select(Response.correct, Response.hinted, Response.repeat, Response.created_at).join(Attempt, Attempt.id == Response.attempt_id)
                           .where(Response.user_id == user_id, Response.version_id == vid, Attempt.kind != "exam")))
    today = (now + IST).date()
    days = {ist_date(at) for _, _, rep, at in rows if not rep and at >= since}
    topics = [t for w in weeks for t in w["topics"]]
    quizzes = db.scalar(select(func.count()).select_from(Attempt).join(Blueprint, Blueprint.id == Attempt.blueprint_id)
                        .where(Attempt.user_id == user_id, Attempt.offering_id == offering_id, Attempt.kind == "set",
                               Attempt.status == "finished", Blueprint.kind != "readiness")) or 0
    return game.summary(points=sum(game.answer_xp(c, h, r) for c, h, r, _ in rows), correct=sum(bool(c) and not r for c, _, r, _ in rows),
                        steps=sum(t["passed"] for t in topics), mastered=sum(t["passed"] >= 3 for t in topics),
                        weeks=sum(all(t["status"] in ("strong", "developing") for t in w["topics"]) for w in weeks if w["topics"]),
                        best=game.best_streak(days), quizzes=quizzes, today=sum(1 for _, _, rep, at in rows if not rep and ist_date(at) == today))


def activity(db: Session, user_id, vid, now: datetime) -> dict:
    """Answers given per day (India time) in this course: the streak and the last seven days. Real evidence only."""
    since = now - timedelta(days=60)
    per: dict = {}
    for (at,) in db.execute(select(Response.created_at).where(Response.user_id == user_id, Response.version_id == vid, Response.created_at >= since)):
        d = ist_date(at)
        per[d] = per.get(d, 0) + 1
    today = (now + IST).date()
    return {"streak": streak(set(per), today),
            "week": [{"date": (today - timedelta(days=i)).isoformat(), "answers": per.get(today - timedelta(days=i), 0)} for i in range(6, -1, -1)]}
