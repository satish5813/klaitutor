"""Step 14: release checks, review decisions, publication (freeze + pin) and rollback."""
import difflib
import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import papercheck
from app import bank, outcomes
from app.models import Asset, AssetVersion, Blueprint, CourseVersion, Enrollment, Item, KnowledgeNode, Offering, ReviewComment, Rubric, SourcePage

PRIMARY = "en"


def required(a: Asset) -> bool:
    """Learner-facing core in the primary language: the standard notes, every slide and its narration."""
    return a.language == PRIMARY and (a.kind in ("slide", "tts_script") or (a.kind == "lesson" and a.level == "standard"))


def incomplete(a: Asset) -> str | None:
    """Learners must never get an empty page: a lesson needs what/target and a slide needs a title and content."""
    c = a.content if isinstance(a.content, dict) else {}
    if c.get("skeleton"):
        return f"{a.kind} is still an empty authoring template"
    if a.kind == "lesson" and not (str(c.get("what") or "").strip() and str(c.get("target") or "").strip()):
        return "lesson has no 'what it is' or no learning target"
    if a.kind == "slide" and not (str(c.get("title") or "").strip() and any(c.get(k) for k in ("blocks", "left", "right", "steps", "code", "table"))):
        return "slide has no title or no content"
    return None


def release_check(db: Session, v: CourseVersion) -> dict:
    blockers, warnings = [], []
    assets = list(db.scalars(select(Asset).where(Asset.version_id == v.id)))
    nodes = set(db.scalars(select(KnowledgeNode.external_id).where(KnowledgeNode.version_id == v.id)))
    replaced = {(a.node_id, a.origin) for a in assets if a.kind == "slide" and a.status == "approved"}
    for a in assets:
        ref = {"target_type": "asset", "id": str(a.id), "ref": a.key}
        if a.status == "rejected" and (a.node_id not in nodes or (a.kind == "slide" and any(n == a.node_id and o != a.origin for n, o in replaced))):
            continue  # retired: its topic was removed, or its deck was replaced by approved slides from another source; learners never see it
        if required(a) and a.status != "approved":
            blockers.append({"code": f"asset_{a.status}", "detail": f"required {a.kind} is {a.status}", **ref})
        elif not required(a) and a.status in ("draft", "needs_review", "stale"):
            code = "translation_pending" if a.language != PRIMARY else "optional_pending"
            warnings.append({"code": code, "detail": f"{a.kind} ({a.language}) is {a.status}; learners will not see it", **ref})
        if (a.checks or {}).get("failed"):
            blockers.append({"code": "numeric_check_failed", "detail": f"{a.checks['failed']} code check(s) fail", **ref})
        if required(a) and (gap := incomplete(a)):
            blockers.append({"code": f"{a.kind}_incomplete", "detail": gap, **ref})
        if a.origin in ("ai", "fixture") and a.status == "approved" and not a.source_refs:
            # a demo release may carry model-drafted pictures with no cited span; it stays labelled as demo
            (warnings if v.is_demo else blockers).append({"code": "uncited_claim", "detail": "model-drafted material has no cited source span", **ref})
    items = list(db.scalars(select(Item).where(Item.version_id == v.id)))
    seen: dict[str, Item] = {}
    rubric_ids = _rubrics(db, v)
    for i in items:
        if i.status == "rejected":
            continue
        key = bank._norm(i.stem.get("text", "")) + "|" + "|".join(map(bank._norm, i.stem.get("options") or []))
        if key in seen:
            blockers.append({"code": "duplicate_question", "target_type": "item", "id": str(i.id), "ref": i.external_id,
                             "detail": f"same stem and options as {seen[key].external_id}"})
        seen[key] = i
        if i.status == "approved" and (problems := bank.validate_item(_item_dict(i), rubric_ids)):
            blockers.append({"code": "item_invalid", "target_type": "item", "id": str(i.id), "ref": i.external_id, "detail": problems[0]["message"]})
    for c in papercheck.flags(db, v.id):  # the local SLM's advice: shown to the admin, never blocks a release
        warnings.append({"code": "slm_flag", "target_type": "item", "id": str(c.item_id), "ref": next((i.external_id for i in items if i.id == c.item_id), ""),
                         "detail": f"SLM check: {c.issue}"})
    approved_items = [{"knowledge_ids": i.knowledge_ids, "mode": i.mode, "status": i.status, "type": i.type, "btl": i.btl, "duration_s": i.duration_s}
                      for i in items]
    for b in db.scalars(select(Blueprint).where(Blueprint.version_id == v.id)):
        for pr in bank.check_blueprint({"cells": b.cells, "total_marks": b.total_marks, "controlled": b.controlled, "max_attempts": b.max_attempts,
                                        "duration_min": b.duration_min}, approved_items):
            blockers.append({"code": "blueprint_infeasible", "target_type": "blueprint", "id": str(b.id), "ref": b.external_id, "detail": pr["message"]})
    for ob in outcomes.publication_blockers(db, v):
        entry = {"code": ob["code"], "target_type": "outcome", "id": "", "ref": ob["ref"], "detail": ob["detail"]}
        # a demo release may publish without official PO/PSO data; it stays labelled as demo
        (warnings if v.is_demo else blockers).append(entry)
    return {"version_id": str(v.id), "status": v.status, "is_demo": v.is_demo, "ready": not blockers, "blockers": blockers, "warnings": warnings}


def _rubrics(db: Session, v: CourseVersion) -> set[str]:
    return set(db.scalars(select(Rubric.external_id).where(Rubric.version_id == v.id)))


def _item_dict(i: Item) -> dict:
    return {c: getattr(i, c) for c in ("type", "knowledge_ids", "btl", "difficulty", "marks", "dimension", "mode", "stem", "scoring", "hints", "rubric_id")}


def queue(db: Session, v: CourseVersion) -> list[dict]:
    out = []
    for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.status.in_(("draft", "needs_review", "stale", "rejected")))):
        out.append({"target_type": "asset", "id": str(a.id), "ref": a.key, "kind": a.kind, "node": a.node_id, "language": a.language,
                    "status": a.status, "origin": a.origin, "required": required(a), "revision": a.current_no,
                    "checks_failed": (a.checks or {}).get("failed", 0)})
    for i in db.scalars(select(Item).where(Item.version_id == v.id, Item.status.in_(("draft", "rejected")))):
        out.append({"target_type": "item", "id": str(i.id), "ref": i.external_id, "kind": i.type, "node": ",".join(i.knowledge_ids),
                    "language": PRIMARY, "status": i.status, "origin": "model" if i.source.startswith("model") else "author", "required": False,
                    "revision": i.revision, "checks_failed": 0})
    return sorted(out, key=lambda x: (x["status"] == "rejected", not x["required"], x["node"], x["ref"]))


def detail(db: Session, target_type: str, obj) -> dict:
    comments = [{"decision": c.decision, "comment": c.comment, "revision": c.target_revision, "at": c.created_at.isoformat(), "reviewer_id": str(c.reviewer_id)}
                for c in db.scalars(select(ReviewComment).where(ReviewComment.target_type == target_type, ReviewComment.target_id == obj.id)
                                    .order_by(ReviewComment.created_at))]
    if target_type == "asset":
        hist = list(db.scalars(select(AssetVersion).where(AssetVersion.asset_id == obj.id).order_by(AssetVersion.number.desc()).limit(2)))
        diff = _diff(hist[1].content, hist[0].content) if len(hist) == 2 else []
        sources = []
        for ref in obj.source_refs or []:
            if isinstance(ref, dict) and ref.get("page_id"):
                pg = db.get(SourcePage, ref["page_id"])
                sources.append({"ref": ref, "text": (pg.corrected_text or pg.text)[:2000] if pg else None})
            else:
                sources.append({"ref": ref, "text": None})
        return {"target_type": "asset", "id": str(obj.id), "ref": obj.key, "status": obj.status, "revision": obj.current_no, "content": obj.content,
                "checks": obj.checks, "sources": sources, "diff": diff, "comments": comments, "origin": obj.origin, "kind": obj.kind}
    return {"target_type": "item", "id": str(obj.id), "ref": obj.external_id, "status": obj.status, "revision": obj.revision,
            "content": {"stem": obj.stem, "scoring": obj.scoring, "hints": obj.hints, "rubric_id": obj.rubric_id}, "checks": {},
            "sources": [{"ref": obj.source, "text": None}] if obj.source else [], "diff": [], "comments": comments, "origin": obj.source, "kind": obj.type}


def _diff(a, b) -> list[str]:
    fa = json.dumps(a, indent=1, ensure_ascii=False, sort_keys=True).splitlines()
    fb = json.dumps(b, indent=1, ensure_ascii=False, sort_keys=True).splitlines()
    return list(difflib.unified_diff(fa, fb, "previous", "current", lineterm="", n=1))[:400]


STATUS_FOR = {"accept": "approved", "reject": "rejected", "changes": "needs_review"}


def decide(db: Session, v: CourseVersion, target_type: str, obj, decision: str, comment: str, reviewer_id) -> None:
    rev = obj.current_no if target_type == "asset" else obj.revision
    db.add(ReviewComment(tenant_id=v.tenant_id, version_id=v.id, target_type=target_type, target_id=obj.id, target_revision=rev,
                         reviewer_id=reviewer_id, decision=decision, comment=comment))
    if decision in STATUS_FOR:
        obj.status = STATUS_FOR[decision] if target_type == "asset" or decision != "changes" else "draft"


def publish(db: Session, v: CourseVersion, user_id, offerings: list[Offering]) -> dict:
    """Freeze the version. Existing enrollments keep their pinned release; chosen offerings serve it to new enrollments."""
    v.status, v.published_at, v.published_by = "published", datetime.now(UTC), user_id
    pinned = 0
    for off in offerings:
        for e in db.scalars(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.version_id.is_(None))):
            e.version_id = off.current_version_id or v.id  # pin what they were (or will be) studying
            pinned += 1
        off.current_version_id = v.id
    return {"pinned": pinned, "offerings": [str(o.id) for o in offerings]}


def rollback(db: Session, v: CourseVersion, target: CourseVersion, offerings: list[Offering], repin: bool) -> dict:
    """Point offerings back at an earlier published release; optionally move learners pinned to the bad release."""
    moved = 0
    for off in offerings:
        if off.current_version_id == v.id:
            off.current_version_id = target.id
        if repin:
            for e in db.scalars(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.version_id == v.id)):
                e.version_id = target.id
                moved += 1
    v.status = "retired"
    return {"moved_enrollments": moved, "offerings": [str(o.id) for o in offerings]}
