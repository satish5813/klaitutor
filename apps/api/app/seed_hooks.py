"""Later steps register extra demo seeding here (course structure, content, bank ...). Each hook is idempotent."""
from sqlalchemy import func, select

from app import curriculum
from app.models import AuditLog, CourseVersion, Enrollment, KnowledgeNode


def seed_structure(db, w):
    v = db.scalar(select(CourseVersion).where(CourseVersion.course_id == w["course"].id).order_by(CourseVersion.number))
    if v is None:
        v = CourseVersion(tenant_id=w["tenant"].id, course_id=w["course"].id, number=1, status="draft", is_demo=True,
                          label="Demo release · proposed mapping, PO/PSO pending")
        db.add(v)
        db.flush()
    w["version"] = v
    if not db.scalar(select(func.count()).select_from(KnowledgeNode).where(KnowledgeNode.version_id == v.id)):
        curriculum.import_course_json(db, v, w["spec"])


def seed_material(db, w):
    from app.content.seed import seed_content
    if w["version"].status != "draft":  # released versions are frozen; edit through a new draft
        return
    seed_content(db, w["version"])
    course = w["course"]
    if "assessment" not in (course.settings or {}):  # demo mix for a business-analytics course; editable in /admin/bank
        course.settings = {**(course.settings or {}), "assessment": {
            "weights": {"mcq": 25, "numeric": 25, "coding": 20, "short": 10, "case": 20}, "disabled_types": []}}


def seed_release(db, w):
    """Publish the demo version through the same release gate staff use, and serve it to the demo offering."""
    from app import release
    v, off = w["version"], w["offering"]
    if v.status == "draft":
        v.meta = {**(v.meta or {}), "structure_approved": True}
        rc = release.release_check(db, v)
        if not rc["ready"]:
            print("Demo release not published; blockers:", [b["code"] + ":" + b["ref"] for b in rc["blockers"]][:10])
            return
        out = release.publish(db, v, w["users"]["admin"].id, [off])
        db.add(AuditLog(tenant_id=v.tenant_id, actor_id=None, action="version.publish", target_type="version", target_id=str(v.id),
                        detail={"by": "seed", "demo": True, "warnings": len(rc["warnings"]), **out}))
    if off.current_version_id is None:
        off.current_version_id = v.id
    db.flush()
    for e in db.scalars(select(Enrollment).where(Enrollment.offering_id == off.id, Enrollment.version_id.is_(None))):
        e.version_id = off.current_version_id


def seed_faq(db, w):
    """Demo FAQs for the release the demo offering serves (FAQs may be added after a release is frozen)."""
    from app.content.seed import seed_assignments, seed_faqs
    off = w["offering"]
    if off.current_version_id:
        v = db.get(CourseVersion, off.current_version_id)
        seed_faqs(db, v)
        seed_assignments(db, v)


HOOKS: list = [seed_structure, seed_material, seed_release, seed_faq]
