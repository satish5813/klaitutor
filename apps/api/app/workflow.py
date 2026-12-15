"""The six steps that take a course version from uploaded files to a published release, each with a plain status
and the next thing to do. Read-only: it summarises what the step screens already record."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import outcomes, release
from app.models import Asset, CourseVersion, Item, KnowledgeEdge, KnowledgeNode, SourceDocument

PRIMARY = "en"


def _step(key: str, title: str, done: bool, summary: str, todo: str = "") -> dict:
    return {"key": key, "title": title, "state": "done" if done else "todo", "summary": summary, "next": "" if done else todo}


def steps(db: Session, v: CourseVersion) -> dict:
    docs = list(db.scalars(select(SourceDocument).where(SourceDocument.course_id == v.course_id)))
    concepts = {n.external_id: n for n in db.scalars(select(KnowledgeNode).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "concept"))}
    n = len(concepts)
    approved = bool((v.meta or {}).get("structure_approved"))
    unread = sum(d.status in ("queued", "needs_review", "failed") for d in docs)
    if not docs and not n:
        todo = "Upload the course PDF or the saved course page"
    elif not n:
        todo = "Parse the sources to find modules, weeks and topics"
    elif not approved:
        todo = "Check the topics, then approve the structure"
    else:
        todo = ""
    out = [_step("structure", "Sources & structure", n > 0 and approved,  # topics may also be typed in by hand
                 f"{len(docs)} file{'s' * (len(docs) != 1)}" + (f" ({unread} to check)" if unread else "") + f" · {n} topics"
                 + (" · structure approved" if approved else ""), todo)]

    blockers = outcomes.publication_blockers(db, v)
    m = outcomes.matrix(db, v)
    mapped = sum(1 for r in m["rows"] if r["co"] and r["btl"])
    first = blockers[0]["detail"] + (f" ({blockers[0]['ref']})" if blockers[0]["ref"] not in ("PO", "CO-PO") else "") if blockers else ""
    out.append(_step("outcomes", "Outcomes (CO / PO, levels)", not blockers,
                     f"{len(m['cos'])} COs · {sum(p['official'] for p in m['pos'])} confirmed POs · {sum(lk['approved'] for lk in m['links'])} CO–PO links"
                     f" · {mapped}/{len(m['rows'])} topics with CO and level", first))

    edges = list(db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.version_id == v.id)))
    linked = {e.source_id for e in edges} | {e.target_id for e in edges}
    waiting = sum(e.status != "approved" for e in edges)
    alone = sum(1 for k in concepts if k not in linked)
    out.append(_step("prerequisites", "Prerequisites", bool(edges) and not waiting,
                     f"{len(edges)} links" + (f" · {waiting} waiting for approval" if waiting else "") + (f" · {alone} topics not linked" if alone else ""),
                     "Approve the proposed links" if waiting else "Add 'requires' links between topics" if not edges else ""))

    lessons = {a.node_id: a for a in db.scalars(select(Asset).where(Asset.version_id == v.id, Asset.kind == "lesson",
                                                                    Asset.language == PRIMARY, Asset.level == "standard"))}
    ok = sum(1 for k in concepts if k in lessons and lessons[k].status == "approved")
    drafts = sum(1 for k in concepts if k in lessons and lessons[k].status != "approved")
    missing = n - ok - drafts
    found = list(db.scalars(select(KnowledgeNode.external_id).where(KnowledgeNode.version_id == v.id, KnowledgeNode.kind == "foundation")))
    pre = f" · prerequisite topics {sum(k in lessons for k in found)}/{len(found)} with lessons" if found else ""
    out.append(_step("material", "Material (lessons, slides)", n > 0 and ok == n,
                     f"{ok}/{n} lessons approved" + (f" · {drafts} in draft or review" if drafts else "")
                     + (f" · {missing} not started" if missing else "") + pre,
                     f"Build or write lessons for {missing} topics" if missing else f"Finish and send {drafts} lessons for review" if drafts else
                     "Parse the course first"))

    items = list(db.scalars(select(Item).where(Item.version_id == v.id, Item.status != "rejected")))
    good = [i for i in items if i.status == "approved"]
    covered = {k for i in good for k in i.knowledge_ids}
    bare = sum(1 for k in concepts if k not in covered)
    out.append(_step("bank", "Question bank", n > 0 and not bare,
                     f"{len(items)} questions ({len(good)} approved)" + (f" · {bare} topics without an approved question" if bare else ""),
                     f"Add questions for {bare} topics" if bare else "Parse the course first"))

    rc = release.release_check(db, v)
    if v.status == "published":
        summary, todo = "Published" + (f" on {v.published_at:%d %b %Y}" if v.published_at else ""), ""
    elif rc["ready"]:
        summary, todo = "Ready to publish", "Publish to the class"
    else:
        summary, todo = f"{len(rc['blockers'])} blockers before publishing", rc["blockers"][0]["detail"]
    out.append(_step("review", "Review & publish", v.status == "published", summary, todo))

    nxt = next((s for s in out if s["state"] == "todo"), None)
    return {"version_id": str(v.id), "status": v.status, "is_demo": v.is_demo, "steps": out,
            "autopilot": (v.meta or {}).get("autopilot"), "done": sum(s["state"] == "done" for s in out),
            "next": {"key": nxt["key"], "title": nxt["title"], "action": nxt["next"]} if nxt else None}

