"""Seed curated DEMO material into a course version. Idempotent: unchanged content is a no-op."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import assets, verify
from app.content.demo_assets import ALTERNATIVES, MISCONCEPTIONS, SLIDES, SLIDES_TE
from app.content.demo_bank import BLUEPRINTS, ITEMS, RUBRICS
from app.content.demo_lessons import LESSONS, REF
from app.models import Blueprint, Item, Rubric


def _curated(db, v, key, *, status=None, **kw):
    a, _ = assets.save(db, v, key, origin="curated", is_demo=True, source_refs=REF, note="curated demo content",
                       status=status or "approved", **kw)
    checks = verify.checks_of(kw["content"])
    if checks:
        a.checks = verify.run_checks(checks)
        if a.checks["failed"]:
            a.status = "needs_review"  # a failed numeric claim can never ship as approved
    return a


def seed_content(db, v):
    for L in LESSONS:
        # Telugu drafts await local-language review; English curated notes are authored and checked.
        _curated(db, v, f"lesson:{L['node']}:{L['level']}:{L['language']}", node_id=L["node"], kind="lesson", level=L["level"],
                 language=L["language"], content=L, status="approved" if L["language"] == "en" else "needs_review")
    for lang, decks in (("en", SLIDES), ("te", SLIDES_TE)):
        status = "approved" if lang == "en" else "needs_review"
        for node, deck in decks.items():
            for n, s in enumerate(deck, 1):
                sk = f"slide:{node}:{lang}:{n:02d}"
                _curated(db, v, sk, node_id=node, kind="slide", language=lang, status=status, content={**s, "n": n, "deck": f"{node}:{lang}"})
                _curated(db, v, f"tts:{node}:{lang}:{n:02d}", node_id=node, kind="tts_script", language=lang, status=status,
                         content={"script": s["speakerNotes"], "n": n}, depends_on=[sk])
    for alt in ALTERNATIVES:
        _curated(db, v, f"alt:{alt['node']}:{alt['method']}", node_id=alt["node"], kind="alternative", method=alt["method"], content=alt)
    for m in MISCONCEPTIONS:
        _curated(db, v, f"misc:{m['id']}", node_id=m["node"], kind="misconception", content=m)
    for r in RUBRICS:
        row = db.scalar(select(Rubric).where(Rubric.version_id == v.id, Rubric.external_id == r["external_id"]))
        if row is None:
            db.add(Rubric(tenant_id=v.tenant_id, version_id=v.id, **r))
    for it in ITEMS:
        if db.scalar(select(Item.id).where(Item.version_id == v.id, Item.external_id == it["external_id"])) is None:
            db.add(Item(tenant_id=v.tenant_id, version_id=v.id, status="approved", is_demo=True, **it))
    for b in BLUEPRINTS:
        if db.scalar(select(Blueprint.id).where(Blueprint.version_id == v.id, Blueprint.external_id == b["external_id"])) is None:
            db.add(Blueprint(tenant_id=v.tenant_id, version_id=v.id, **b))
    db.flush()
    seed_faqs(db, v)
    seed_assignments(db, v)


FAQS = [
    ("W3.1", "Why does COUNT(*) give 1 for a customer with no orders?",
     "After a LEFT JOIN a customer with no orders still has one row, with NULL in the order columns. COUNT(*) counts that row. "
     "COUNT(o.id) skips NULLs, so it gives 0.", "lesson:W3.1:standard:en#failure_mode"),
    ("W3.1", "When should I use LEFT JOIN instead of INNER JOIN?",
     "Use LEFT JOIN when every row of the first table must stay, even without a match (for example customers who never ordered). "
     "INNER JOIN keeps only rows that match on both sides.", "lesson:W3.1:standard:en#what"),
    ("F4", "Which table holds the foreign key in a one-to-many relationship?",
     "The 'many' side. Each order stores its customer's id (orders.customer_id), so the foreign key lives in orders.", "lesson:F4:standard:en#what"),
    ("W7.2", "Which number goes at the bottom of a stage conversion rate?",
     "The number of people who reached the previous stage, not the top of the funnel. Stage rate = moved on ÷ entered this stage.",
     "lesson:W7.2:standard:en#what"),
]


def seed_faqs(db: Session, v) -> None:
    """Curated DEMO FAQs, cited to approved notes. Added once per release; FAQs can grow after a release is frozen."""
    from datetime import UTC, datetime

    from app.models import Faq
    for node, q, a, cite in FAQS:
        if db.scalar(select(Faq.id).where(Faq.version_id == v.id, Faq.question == q)) is None:
            db.add(Faq(tenant_id=v.tenant_id, version_id=v.id, node_id=node, language="en", question=q, answer=a, origin="curated", status="approved",
                       supported=True, citations=[{"id": cite, "label": "Course notes (demo)"}], is_demo=True, created_at=datetime.now(UTC)))
    db.flush()


def seed_assignments(db: Session, v) -> None:
    """DEMO assignments and lab. Added once per release (assignments, like FAQs, may be added after a release is frozen)."""
    from app.content.demo_assignments import ASSIGNMENTS
    from app.content.demo_assignments import RUBRICS as LAB_RUBRICS
    from app.models import Assignment
    for r in LAB_RUBRICS:
        if db.scalar(select(Rubric.id).where(Rubric.version_id == v.id, Rubric.external_id == r["external_id"])) is None:
            db.add(Rubric(tenant_id=v.tenant_id, version_id=v.id, **r))
    db.flush()
    rub = {r.external_id: r.id for r in db.scalars(select(Rubric).where(Rubric.version_id == v.id))}
    for a in ASSIGNMENTS:
        if db.scalar(select(Assignment.id).where(Assignment.version_id == v.id, Assignment.external_id == a["external_id"])) is None:
            fields = {k: val for k, val in a.items() if k != "rubric"}
            db.add(Assignment(tenant_id=v.tenant_id, version_id=v.id, rubric_id=rub.get(a["rubric"]), is_demo=True, **fields))
    from app.content.demo_viva import VIVA_ITEMS
    for it in VIVA_ITEMS:
        if db.scalar(select(Item.id).where(Item.version_id == v.id, Item.external_id == it["external_id"])) is None:
            db.add(Item(tenant_id=v.tenant_id, version_id=v.id, status="approved", is_demo=True, **it))
    db.flush()
