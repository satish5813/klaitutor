"""Load hand-written topic material (notes, mind map, slides, staged questions) from a JSON file into a course version.

Everything lands as a draft with origin "authored" and a `written_by` line, so reviewers see who wrote it; Release review
approves it like any other draft. Builds never overwrite authored assets. Run: python -m app.authored VERSION_ID FILE.json"""
import json
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import assets, bank
from app.models import Asset, AuditLog, CourseVersion, Item, KnowledgeNode, Rubric

ORIGIN = "authored"


def load(db: Session, v: CourseVersion, data: dict, actor_id=None, origin: str = ORIGIN, prefix: str = "AU") -> dict:
    node = data["node"]
    known = set(db.scalars(select(KnowledgeNode.external_id).where(KnowledgeNode.version_id == v.id)))
    if node not in known:
        raise ValueError(f"topic {node} is not in this version")
    by = data.get("written_by") or "hand-written"
    refs, lang = data.get("source_refs") or [], data.get("language", "en")
    lesson_key = f"lesson:{node}:standard:{lang}"
    common = {"node_id": node, "language": lang, "origin": origin, "status": "draft", "user_id": actor_id, "note": by}
    assets.save(db, v, lesson_key, kind="lesson", content={**data["lesson"], "written_by": by}, source_refs=refs, **common)
    if mm := data.get("mindmap"):
        assets.save(db, v, f"mindmap:{node}:standard:{lang}", kind="mindmap", content={**mm, "written_by": by, "issues": []},
                    depends_on=[lesson_key], source_refs=[lesson_key], **common)
    slide_keys = []
    for n, sl in enumerate(data.get("slides") or [], 1):
        k = f"slide:{node}:{lang}:{n:02d}"
        assets.save(db, v, k, kind="slide", content={**sl, "n": n, "deck": f"{node}:{lang}", "citationIds": sl.get("citationIds") or [lesson_key]},
                     depends_on=[lesson_key], source_refs=[lesson_key], **common)
        slide_keys.append(k)
    if slide_keys:  # slides left over from a longer earlier deck of this topic
        for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.kind == "slide", Asset.node_id == node, Asset.language == lang,
                                                Asset.key.not_in(slide_keys), Asset.status != "rejected")):
            a.status = "rejected"
        assets.save(db, v, f"deck:{node}:standard:{lang}", kind="slide_deck",
                    content={"draft": {"slides": data["slides"]}, "slides": slide_keys, "written_by": by, "issues": []},
                    depends_on=[lesson_key], source_refs=[lesson_key], **common)
    rubrics = set(db.scalars(select(Rubric.external_id).where(Rubric.version_id == v.id)))
    for r in data.get("rubrics") or []:
        row = db.scalar(select(Rubric).where(Rubric.version_id == v.id, Rubric.external_id == r["id"]))
        if row is None:
            row = Rubric(tenant_id=v.tenant_id, version_id=v.id, external_id=r["id"])
            db.add(row)
        row.title, row.criteria = r["title"], r["criteria"]
        rubrics.add(r["id"])
    made, problems = [], []
    for i, q in enumerate(data.get("questions") or [], 1):
        ext = q.get("id") or f"{prefix}-{node}-{i:02d}"
        fields = {"type": q.get("type", "mcq"), "knowledge_ids": q.get("knowledge_ids") or [node], "btl": q["btl"], "difficulty": q["difficulty"],
                  "marks": q.get("marks", 1),
                  "dimension": q.get("dimension", "application"), "mode": q.get("mode", "both"), "stem": q["stem"], "scoring": q["scoring"],
                  "hints": q.get("hints") or [], "co_code": q.get("co"), "rubric_id": q.get("rubric_id")}
        if bad := bank.validate_item(fields, rubrics):
            problems.append({"question": ext, "problems": bad})
            continue
        if unknown := [x for x in [*(q["scoring"].get("needs") or []), *fields["knowledge_ids"]] if x not in known]:
            problems.append({"question": ext, "problems": [{"code": "unknown_prerequisite", "message": ", ".join(unknown)}]})
            continue
        it = db.scalar(select(Item).where(Item.version_id == v.id, Item.external_id == ext))
        if it is None:
            it = Item(tenant_id=v.tenant_id, version_id=v.id, external_id=ext, revision=0)
            db.add(it)
        for k, val in fields.items():
            setattr(it, k, val)
        it.revision, it.status, it.source = (it.revision or 0) + 1, "draft", f"{by}; needs review"
        made.append(ext)
    retired = []
    prefixes = data.get("retire_drafts") or (["AI-"] if data.get("retire_model_drafts") else [])
    for pre in prefixes if made else []:  # earlier drafts for this topic that were never reviewed (AI- model drafts, AU- hand-written)
        for it in db.scalars(select(Item).where(Item.version_id == v.id, Item.knowledge_ids.contains([node]), Item.status == "draft",
                                                Item.external_id.like(f"{pre}%"))):
            it.status = "rejected"
            retired.append(it.external_id)
    out = {"node": node, "lesson": lesson_key, "slides": len(slide_keys), "questions": made, "retired": retired, "problems": problems}
    db.add(AuditLog(tenant_id=v.tenant_id, actor_id=actor_id, action=f"material.{origin}", target_type="course_version", target_id=str(v.id),
                    detail={**out, "written_by": by}))
    return out


if __name__ == "__main__":
    from app.db import SessionLocal
    with SessionLocal() as s:
        ver = s.get(CourseVersion, uuid.UUID(sys.argv[1]))
        res = load(s, ver, json.load(open(sys.argv[2], encoding="utf-8")), uuid.UUID(sys.argv[3]) if len(sys.argv) > 3 else None)
        if res["problems"]:
            print(json.dumps(res, indent=1))
            sys.exit(1)
        s.commit()
        print(json.dumps(res, indent=1))
