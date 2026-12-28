"""All persistent models. UUID keys, tenant scope on every row, UTC timestamps."""
import uuid
from datetime import date, datetime

from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, Row, Tenanted

ROLES = ("admin", "coordinator", "faculty", "learner", "auditor")
STAFF_ROLES = ("admin", "coordinator", "faculty", "auditor")


# ---------------------------------------------------------------- 02 access
class Tenant(Base, Row):
    __tablename__ = "tenant"
    external_id: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class OrgUnit(Base, Tenanted):
    """campus / department / programme / cohort, nested through parent_id."""
    __tablename__ = "org_unit"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "external_id"),)
    kind: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("org_unit.id"))


class Term(Base, Tenanted):
    __tablename__ = "term"
    __table_args__ = (UniqueConstraint("tenant_id", "external_id"),)
    external_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    starts_on: Mapped[date | None]
    ends_on: Mapped[date | None]


class Course(Base, Tenanted):
    __tablename__ = "course"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    credits: Mapped[float | None]
    ltps: Mapped[str | None] = mapped_column(String(40))
    weeks: Mapped[int | None]
    language: Mapped[str] = mapped_column(String(10), default="en")
    discipline: Mapped[str] = mapped_column(String(80), default="general")
    settings: Mapped[dict] = mapped_column(default=dict)
    programme_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("org_unit.id"))


class CourseVersion(Base, Tenanted):
    __tablename__ = "course_version"
    __table_args__ = (UniqueConstraint("course_id", "number"),)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id"), index=True)
    number: Mapped[int]
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|published|retired
    label: Mapped[str] = mapped_column(String(200), default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    based_on_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("course_version.id"))
    published_at: Mapped[datetime | None]
    published_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    meta: Mapped[dict] = mapped_column(default=dict)


class Offering(Base, Tenanted):
    __tablename__ = "offering"
    __table_args__ = (UniqueConstraint("tenant_id", "external_id"),)
    external_id: Mapped[str] = mapped_column(String(64))
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id"), index=True)
    term_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("term.id"))
    cohort_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("org_unit.id"))
    title: Mapped[str] = mapped_column(String(300))
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("course_version.id"))


class User(Base, Tenanted):
    __tablename__ = "app_user"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str | None] = mapped_column(String(300))
    locale: Mapped[str] = mapped_column(String(10), default="en")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    preferences: Mapped[dict] = mapped_column(default=dict)
    # institution record, set by staff or an import: institution_id (roll no / employee id), programme, year, section,
    # department; must_change_password after a temporary password. Not editable by the user.
    profile: Mapped[dict] = mapped_column(default=dict, server_default="{}")


class RoleAssignment(Base, Tenanted):
    """role at tenant scope (offering_id and cohort_id null) or narrowed to one offering/cohort."""
    __tablename__ = "role_assignment"
    __table_args__ = (UniqueConstraint("user_id", "role", "offering_id", "cohort_id"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    offering_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("offering.id"))
    cohort_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("org_unit.id"))


class Enrollment(Base, Tenanted):
    __tablename__ = "enrollment"
    __table_args__ = (UniqueConstraint("user_id", "offering_id"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offering.id"), index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("course_version.id"))  # pinned release
    status: Mapped[str] = mapped_column(String(20), default="active")


class AuthSession(Base, Row):
    __tablename__ = "auth_session"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]


class AuditLog(Base, Row):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_tenant_time", "tenant_id", "created_at"),)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenant.id"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str] = mapped_column(String(60), default="")
    target_id: Mapped[str] = mapped_column(String(80), default="")
    detail: Mapped[dict] = mapped_column(default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64))


# ---------------------------------------------------------------- 04 intake / 08 jobs
class SourceDocument(Base, Tenanted):
    __tablename__ = "source_document"
    __table_args__ = (Index("ix_source_hash", "tenant_id", "sha256"),)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # handout|syllabus|slm|notes|book|pptx|lab|rubric|past_paper|other
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    rights: Mapped[str] = mapped_column(String(30))  # owned|licensed|open|permission_pending|unknown
    rights_note: Mapped[str] = mapped_column(Text, default="")
    version_no: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|extracted|needs_review|quarantined|failed
    storage_key: Mapped[str | None] = mapped_column(String(300))
    flags: Mapped[list] = mapped_column(default=list)
    reused_from_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_document.id"))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))


class SourcePage(Base, Tenanted):
    __tablename__ = "source_page"
    __table_args__ = (UniqueConstraint("document_id", "page_no"),)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_document.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int]
    text: Mapped[str] = mapped_column(Text, default="")
    corrected_text: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(10), default="text")  # text|ocr|none
    flags: Mapped[list] = mapped_column(default=list)
    tables: Mapped[list] = mapped_column(default=list)


class Job(Base, Tenanted):
    __tablename__ = "job"
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|succeeded|failed|cancelled|paused|blocked
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    payload: Mapped[dict] = mapped_column(default=dict)
    result: Mapped[dict] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    build_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("build.id"), index=True)
    depends_on: Mapped[list] = mapped_column(default=list)
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class Build(Base, Tenanted):
    __tablename__ = "build"
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="planned")  # planned|running|paused|cancelled|done|failed
    options: Mapped[dict] = mapped_column(default=dict)  # language, depth, formats, budget_paise
    estimate: Mapped[dict] = mapped_column(default=dict)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))


# ---------------------------------------------------------------- 05/06 curriculum + knowledge graph
NODE_KINDS = ("programme", "course", "cluster", "foundation", "module", "week", "topic", "concept", "competency")
EDGE_TYPES = ("contains", "requires", "recommended", "related", "applies", "assesses")


class KnowledgeNode(Base, Tenanted):
    """Versioned node. external_id is the stable key across versions (e.g. W3.1)."""
    __tablename__ = "knowledge_node"
    __table_args__ = (UniqueConstraint("version_id", "external_id"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(300))
    name_te: Mapped[str | None] = mapped_column(String(300))
    parent_external_id: Mapped[str | None] = mapped_column(String(80))
    position: Mapped[int] = mapped_column(default=0)
    attrs: Mapped[dict] = mapped_column(default=dict)  # co, btl, week, module, hours, objectives, sources, inferred, pending


class KnowledgeEdge(Base, Tenanted):
    __tablename__ = "knowledge_edge"
    __table_args__ = (UniqueConstraint("version_id", "source_id", "target_id", "type"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(String(80))  # external ids; hard prerequisite points foundation -> dependent
    target_id: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(20))
    min_btl: Mapped[int | None]
    evidence: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed|approved


# ---------------------------------------------------------------- 07 outcomes
class Outcome(Base, Tenanted):
    __tablename__ = "outcome"
    __table_args__ = (UniqueConstraint("version_id", "kind", "code"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(5))  # CO|PO|PSO
    code: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text, default="")
    official: Mapped[bool] = mapped_column(Boolean, default=False)  # only true when confirmed from institutional source
    target_btl: Mapped[int | None]
    source: Mapped[str] = mapped_column(Text, default="")


class OutcomeLink(Base, Tenanted):
    __tablename__ = "outcome_link"
    __table_args__ = (UniqueConstraint("version_id", "co_code", "po_code"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    co_code: Mapped[str] = mapped_column(String(20))
    po_code: Mapped[str] = mapped_column(String(20))
    strength: Mapped[int] = mapped_column(default=1)  # 1 low, 2 medium, 3 high
    approved: Mapped[bool] = mapped_column(Boolean, default=False)


class Mapping(Base, Tenanted):
    """Concept/slide/exercise/question/rubric criterion -> knowledge id, CO and target BTL."""
    __tablename__ = "outcome_mapping"
    __table_args__ = (UniqueConstraint("version_id", "target_type", "target_ref"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(20))  # concept|slide|exercise|question|rubric_criterion
    target_ref: Mapped[str] = mapped_column(String(120))
    knowledge_id: Mapped[str | None] = mapped_column(String(80))
    co_code: Mapped[str | None] = mapped_column(String(20))
    btl: Mapped[int | None]
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------- 08/10/11/12 assets
class Asset(Base, Tenanted):
    """Any learning asset: lesson note, slide deck, slide, flashcards, simulation, question, TTS script ...
    `key` is unique per version, e.g. lesson:W3.1:standard:en or slide:W3.1:en:7."""
    __tablename__ = "asset"
    __table_args__ = (UniqueConstraint("version_id", "key"), Index("ix_asset_node", "version_id", "node_id", "kind"))
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(200))
    node_id: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(30))
    level: Mapped[str] = mapped_column(String(20), default="standard")  # foundation|standard|advanced
    language: Mapped[str] = mapped_column(String(10), default="en")
    method: Mapped[str] = mapped_column(String(40), default="")  # teaching method for alternatives
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|needs_review|approved|rejected|stale
    origin: Mapped[str] = mapped_column(String(20), default="manual")  # curated|manual|fixture|ai|template
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    content: Mapped[dict] = mapped_column(default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    depends_on: Mapped[list] = mapped_column(default=list)  # asset keys this asset was derived from
    source_refs: Mapped[list] = mapped_column(default=list)
    checks: Mapped[dict] = mapped_column(default=dict)
    current_no: Mapped[int] = mapped_column(default=1)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    rights: Mapped[str] = mapped_column(String(30), default="owned")
    updated_at: Mapped[datetime | None]


class AssetVersion(Base, Tenanted):
    __tablename__ = "asset_version"
    __table_args__ = (UniqueConstraint("asset_id", "number"),)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("asset.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    content: Mapped[dict] = mapped_column(default=dict)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))


# ---------------------------------------------------------------- 09/26 model gateway, usage and budget
class ProviderPrice(Base, Tenanted):
    """Dated provider rate in paise per unit (high precision). Units: input_token, cached_input_token, output_token,
    image, speech_minute, storage_gb_month, compute_hour."""
    __tablename__ = "provider_price"
    __table_args__ = (UniqueConstraint("tenant_id", "provider", "model", "unit", "effective_from"),)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(30))
    paise_per_unit: Mapped[Decimal] = mapped_column(Numeric(24, 12))
    effective_from: Mapped[date]
    fx_basis: Mapped[str] = mapped_column(String(200), default="")
    tax_basis: Mapped[str] = mapped_column(String(200), default="")
    source: Mapped[str] = mapped_column(String(300), default="")


class Budget(Base, Tenanted):
    __tablename__ = "budget"
    __table_args__ = (UniqueConstraint("tenant_id", "scope", "scope_ref", "period"),)
    scope: Mapped[str] = mapped_column(String(20))  # global|course|provider|learner_allowance (per learner; scope_ref "")
    scope_ref: Mapped[str] = mapped_column(String(80), default="")
    period: Mapped[str] = mapped_column(String(20), default="2026-27")
    cap_paise: Mapped[int]
    alerted: Mapped[list] = mapped_column(default=list)  # thresholds already alerted (70, 90)
    kill_switch: Mapped[bool] = mapped_column(Boolean, default=False)


class BudgetReservation(Base, Tenanted):
    __tablename__ = "budget_reservation"
    budget_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("budget.id"), index=True)
    course_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("course.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    reserved_paise: Mapped[int]  # conservative upper bound, rounded up
    actual_paise: Mapped[Decimal | None] = mapped_column(Numeric(24, 6))
    status: Mapped[str] = mapped_column(String(20), default="held")  # held|settled|released|unknown
    purpose: Mapped[str] = mapped_column(String(60), default="")
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job.id"))
    provider: Mapped[str] = mapped_column(String(40), default="")
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"), index=True)  # learner-attributable spend
    basis: Mapped[str] = mapped_column(String(30), default="")  # provider_usage|upper_bound|admin_entered (how actual was set)


class ModelUsage(Base, Tenanted):
    __tablename__ = "model_usage"
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))
    provider_request_id: Mapped[str] = mapped_column(String(200), unique=True)
    template: Mapped[str] = mapped_column(String(40))
    template_version: Mapped[str] = mapped_column(String(20))
    purpose: Mapped[str] = mapped_column(String(60), default="")
    course_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("course.id"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job.id"), index=True)
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("budget_reservation.id"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"), index=True)
    input_tokens: Mapped[int] = mapped_column(default=0)
    cached_input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    images: Mapped[int] = mapped_column(default=0)
    speech_seconds: Mapped[int] = mapped_column(default=0)
    cost_paise: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=Decimal(0))
    price_ids: Mapped[list] = mapped_column(default=list)
    outcome: Mapped[str] = mapped_column(String(20), default="ok")  # ok|malformed|error|unknown|declined (answer dropped: not backed by the notes)
    latency_ms: Mapped[int] = mapped_column(default=0)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 3))  # share of the answer's words found in the notes it cites (small local model only)


# ---------------------------------------------------------------- 13 assessment authoring
class Item(Base, Tenanted):
    """Question. `stem` is learner-facing; `scoring` (key, validator, solution, distractor tags) never leaves the server
    for learners."""
    __tablename__ = "item"
    __table_args__ = (UniqueConstraint("version_id", "external_id", "revision"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(80))
    revision: Mapped[int] = mapped_column(default=1)
    type: Mapped[str] = mapped_column(String(20))  # mcq|multi|short|numeric|coding|case|assignment|oral
    knowledge_ids: Mapped[list] = mapped_column(default=list)
    co_code: Mapped[str | None] = mapped_column(String(20))
    po_ref: Mapped[str | None] = mapped_column(String(40))
    btl: Mapped[int] = mapped_column(default=2)
    difficulty: Mapped[int] = mapped_column(default=2)
    duration_s: Mapped[int] = mapped_column(default=90)
    marks: Mapped[float] = mapped_column(default=1)
    dimension: Mapped[str] = mapped_column(String(30), default="application")  # conceptual|application|higher_reasoning|explanation
    context: Mapped[str] = mapped_column(String(80), default="")  # scenario family; differing context = transfer evidence
    is_transfer: Mapped[bool] = mapped_column(Boolean, default=False)
    mode: Mapped[str] = mapped_column(String(20), default="both")  # practice|controlled|both
    stem: Mapped[dict] = mapped_column(default=dict)
    scoring: Mapped[dict] = mapped_column(default=dict)
    hints: Mapped[list] = mapped_column(default=list)
    alternates: Mapped[list] = mapped_column(default=list)
    rubric_id: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|approved|rejected
    variant_of: Mapped[str | None] = mapped_column(String(80))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)



class PaperCheck(Base, Tenanted):
    """The local SLM's reading of one question revision: clear, one right answer, key right. Advice for the admin only: it never blocks,
    changes or approves a question."""
    __tablename__ = "paper_check"
    __table_args__ = (UniqueConstraint("item_id", "item_revision"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"))
    item_revision: Mapped[int] = mapped_column(default=1)
    model: Mapped[str] = mapped_column(String(120))
    ok: Mapped[bool] = mapped_column(Boolean)
    issue: Mapped[str] = mapped_column(Text, default="")

class Rubric(Base, Tenanted):
    __tablename__ = "rubric"
    __table_args__ = (UniqueConstraint("version_id", "external_id"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200))
    criteria: Mapped[list] = mapped_column(default=list)  # [{id, text, max, dimension, knowledge_id}]


class Blueprint(Base, Tenanted):
    __tablename__ = "blueprint"
    __table_args__ = (UniqueConstraint("version_id", "external_id"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))  # micro|topic|module|major|final|diagnostic
    controlled: Mapped[bool] = mapped_column(Boolean, default=False)
    cells: Mapped[list] = mapped_column(default=list)  # [{knowledge_id, btl, type, count, marks}]
    total_marks: Mapped[float] = mapped_column(default=0)
    duration_min: Mapped[int] = mapped_column(default=30)
    max_attempts: Mapped[int | None]  # None = unlimited (practice)
    settings: Mapped[dict] = mapped_column(default=dict)  # proctoring, accommodations, release rules


# ---------------------------------------------------------------- 14 release review
class ReviewComment(Base, Tenanted):
    __tablename__ = "review_comment"
    __table_args__ = (Index("ix_review_target", "target_type", "target_id"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(20))  # asset|item
    target_id: Mapped[uuid.UUID]
    target_revision: Mapped[int] = mapped_column(default=1)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"))
    decision: Mapped[str] = mapped_column(String(20))  # accept|reject|changes|comment
    comment: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------- 12 learner position
class LearnerPosition(Base, Tenanted):
    """Where a learner is, per release, concept and format (slide index, trace frame, flashcard boxes ...)."""
    __tablename__ = "learner_position"
    __table_args__ = (UniqueConstraint("user_id", "version_id", "node_id", "format"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"))
    node_id: Mapped[str] = mapped_column(String(80))
    format: Mapped[str] = mapped_column(String(60))
    position: Mapped[dict] = mapped_column(default=dict)
    updated_at: Mapped[datetime | None]


class TopicMark(Base, Tenanted):
    """The learner's own flags on a topic: read it, has a doubt, wants another example. Private to the learner; staff see class totals only."""
    __tablename__ = "topic_mark"
    __table_args__ = (UniqueConstraint("user_id", "version_id", "node_id"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"))
    node_id: Mapped[str] = mapped_column(String(80))
    marks: Mapped[list] = mapped_column(default=list)  # any of: read | doubt | example
    updated_at: Mapped[datetime | None]


class PersonalModel(Base, Tenanted):
    """A learner's choice about a personal tutor model. Only meaningful when the server switch PERSONAL_MODELS is on; off by default."""
    __tablename__ = "personal_model"
    __table_args__ = (UniqueConstraint("user_id"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    consent: Mapped[bool] = mapped_column(Boolean, default=False)
    consented_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(20), default="collecting")  # collecting | training | ready (the last two are set by the server's trainer)


class PersonalExample(Base, Tenanted):
    """One grounded tutor answer kept, with the learner's agreement, as a training example for their own model. Deleted with the consent."""
    __tablename__ = "personal_example"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"))
    node_id: Mapped[str] = mapped_column(String(80))
    question: Mapped[str] = mapped_column(String(400))
    answer: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(default=list)
    note: Mapped[str] = mapped_column(Text, default="")  # the teaching note the tutor had when it answered


# ---------------------------------------------------------------- 15-17 knowledge state (written by the rule engine)
class KnowledgeState(Base, Tenanted):
    """A learner's current status on one concept in one release. Only the rule engine writes it; models never do."""
    __tablename__ = "knowledge_state"
    __table_args__ = (UniqueConstraint("user_id", "version_id", "node_id"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="unknown")  # unknown|learning|developing|support|verified|revision
    level: Mapped[int | None]  # highest BTL demonstrated with sufficient evidence
    evidence_count: Mapped[int] = mapped_column(default=0)
    transfer_count: Mapped[int] = mapped_column(default=0)
    last_evidence_at: Mapped[datetime | None]
    revision_due_at: Mapped[datetime | None]
    retained: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    decision_id: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime | None]


# ---------------------------------------------------------------- 16 diagnostics, attempts and evidence
class PriorEvidence(Base, Tenanted):
    """Topic-level evidence from an earlier course. Used only to choose probes; never counted as evidence in this course."""
    __tablename__ = "prior_evidence"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    course_code: Mapped[str] = mapped_column(String(40))
    topic: Mapped[str] = mapped_column(String(120))
    result: Mapped[str] = mapped_column(String(20))  # mastered|not_shown
    observed_at: Mapped[datetime]
    source: Mapped[str] = mapped_column(String(200), default="")


class TopicEquivalence(Base, Tenanted):
    """Staff-approved mapping from another course's topic to a concept in this course."""
    __tablename__ = "topic_equivalence"
    __table_args__ = (UniqueConstraint("tenant_id", "course_code", "topic", "course_id", "node_id"),)
    course_code: Mapped[str] = mapped_column(String(40))
    topic: Mapped[str] = mapped_column(String(120))
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course.id", ondelete="CASCADE"))
    node_id: Mapped[str] = mapped_column(String(80))
    approved: Mapped[bool] = mapped_column(Boolean, default=False)


class Attempt(Base, Tenanted):
    __tablename__ = "attempt"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offering.id"))
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id"))
    kind: Mapped[str] = mapped_column(String(20))  # diagnostic|practice|exam
    target_node: Mapped[str | None] = mapped_column(String(80))
    blueprint_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(String(20), default="in_progress")  # in_progress|finished
    state: Mapped[dict] = mapped_column(default=dict)
    started_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class Response(Base, Tenanted):
    """One scored answer. This is the evidence the rule engine reads; each row counts once."""
    __tablename__ = "response"
    attempt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attempt.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id"))
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("item.id"))
    item_revision: Mapped[int]
    node_id: Mapped[str] = mapped_column(String(80))
    answer: Mapped[dict] = mapped_column(default=dict)
    params: Mapped[dict | None]
    correct: Mapped[bool | None]  # None = needs human marking
    marking: Mapped[dict | None]  # a teacher's rubric mark of a written answer: {criteria, total, out_of, by, at, note}
    tag: Mapped[str | None] = mapped_column(String(40))  # misconception / error pattern
    hinted: Mapped[bool] = mapped_column(Boolean, default=False)
    repeat: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # same item and values seen before: not new evidence
    btl: Mapped[int]
    is_transfer: Mapped[bool] = mapped_column(Boolean, default=False)
    context: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime]


class Decision(Base, Tenanted):
    """A rule-engine decision with a replayable, pseudonymous snapshot of its inputs."""
    __tablename__ = "decision"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id"))
    node_id: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(30))
    reason_code: Mapped[str] = mapped_column(String(60))
    evidence_ids: Mapped[list] = mapped_column(default=list)
    target_node: Mapped[str | None] = mapped_column(String(80))
    return_node: Mapped[str | None] = mapped_column(String(80))
    asset_id: Mapped[uuid.UUID | None]
    next_probe_id: Mapped[uuid.UUID | None]
    review_at: Mapped[datetime | None]
    policy_version: Mapped[str] = mapped_column(String(20))
    snapshot: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime]


# ---------------------------------------------------------------- 18 adaptive classroom
class MethodFeedback(Base, Tenanted):
    """Whether a suggested way of learning helped. Feeds the next suggestion; never marks or mastery."""
    __tablename__ = "method_feedback"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id"))
    node_id: Mapped[str] = mapped_column(String(80))
    method: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(20))  # helped|not_helped|dismissed|opened
    decision_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]


# ---------------------------------------------------------------- 19 doubts
class Faq(Base, Tenanted):
    """Verified answers shared with a course release. Generated answers stay private drafts (owner_id) until faculty
    de-identify and approve them; unsupported answers can never be approved."""
    __tablename__ = "faq"
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[str | None] = mapped_column(String(80))
    language: Mapped[str] = mapped_column(String(8), default="en")
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(default=list)
    origin: Mapped[str] = mapped_column(String(20))  # curated|faculty|generated
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|approved|retired
    supported: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    helpful: Mapped[int] = mapped_column(default=0)
    not_helpful: Mapped[int] = mapped_column(default=0)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime]


class Doubt(Base, Tenanted):
    __tablename__ = "doubt"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offering.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id"))
    node_id: Mapped[str | None] = mapped_column(String(80))
    language: Mapped[str] = mapped_column(String(8), default="en")
    status: Mapped[str] = mapped_column(String(20), default="answered")  # answered|awaiting_faculty|closed
    messages: Mapped[list] = mapped_column(default=list)  # [{role, text, source, citations, at, faq_id}]
    helpful: Mapped[bool | None]
    model_calls: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


# ---------------------------------------------------------------- 21 assignments and labs
class Assignment(Base, Tenanted):
    __tablename__ = "assignment"
    __table_args__ = (UniqueConstraint("version_id", "external_id"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))  # written|file|case|spreadsheet|project|lab
    brief: Mapped[str] = mapped_column(Text, default="")
    node_ids: Mapped[list] = mapped_column(default=list)
    rubric_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rubric.id"))
    lab: Mapped[dict] = mapped_column(default=dict)  # {tasks: [{id, prompt, schema, expected_query, groups: [{id, label, visible, setup, remediation}]}]}
    max_revisions: Mapped[int] = mapped_column(default=1)  # resubmissions allowed after feedback
    settings: Mapped[dict] = mapped_column(default=dict)  # ai_feedback, viva, file_types, max_files
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class Submission(Base, Tenanted):
    """One row per revision. Drafts are private to the learner; staff see submitted work."""
    __tablename__ = "submission"
    __table_args__ = (UniqueConstraint("assignment_id", "user_id", "offering_id", "revision"),)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assignment.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offering.id"), index=True)
    revision: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|submitted|returned|graded
    text: Mapped[str] = mapped_column(Text, default="")
    answers: Mapped[dict] = mapped_column(default=dict)  # lab: {task_id: query}
    files: Mapped[list] = mapped_column(default=list)  # [{id, key, name, size, sha256, content_type}]
    ai_feedback: Mapped[dict | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    submitted_at: Mapped[datetime | None]


class Run(Base, Tenanted):
    """A lab query run in the isolated runner. Hidden groups are stored in full and redacted for the learner."""
    __tablename__ = "run"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assignment.id", ondelete="CASCADE"), index=True)
    submission_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("submission.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str] = mapped_column(String(40))
    query: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))  # passed|failed|error|timeout
    groups: Mapped[list] = mapped_column(default=list)
    remediation: Mapped[list] = mapped_column(default=list)
    ms: Mapped[int] = mapped_column(default=0)
    final: Mapped[bool] = mapped_column(Boolean, default=False)  # the run made at submission
    created_at: Mapped[datetime]


class Grade(Base, Tenanted):
    __tablename__ = "grade"
    submission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("submission.id", ondelete="CASCADE"), unique=True)
    criteria: Mapped[list] = mapped_column(default=list)  # [{id, score, max, comment}]
    annotations: Mapped[list] = mapped_column(default=list)  # [{criterion, quote, comment}]
    feedback: Mapped[str] = mapped_column(Text, default="")
    total: Mapped[float] = mapped_column(default=0)
    out_of: Mapped[float] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|released
    graded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    history: Mapped[list] = mapped_column(default=list)  # corrections after release: [{total, previous, by, reason, at}]
    updated_at: Mapped[datetime]


# ---------------------------------------------------------------- 22 voice interviews
class VivaSession(Base, Tenanted):
    __tablename__ = "viva_session"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offering.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id"))
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assignment.id"))
    kind: Mapped[str] = mapped_column(String(20))  # practice|assessed
    language: Mapped[str] = mapped_column(String(8), default="en")
    mode: Mapped[str] = mapped_column(String(10), default="voice")  # voice|typed
    status: Mapped[str] = mapped_column(String(20), default="in_progress")  # in_progress|completed|approved
    state: Mapped[dict] = mapped_column(default=dict)
    audio_seconds: Mapped[int] = mapped_column(default=0)
    result: Mapped[dict | None]
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    approved_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class VivaTurn(Base, Tenanted):
    """One question and the learner's answer. Scoring reads only the (confirmed) words: never voice, accent or speed."""
    __tablename__ = "viva_turn"
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("viva_session.id", ondelete="CASCADE"), index=True)
    n: Mapped[int]
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("item.id"))
    node_id: Mapped[str] = mapped_column(String(80))
    level: Mapped[str] = mapped_column(String(20))  # definition|application|transfer
    prompt_kind: Mapped[str] = mapped_column(String(20), default="question")  # question|follow_up
    prompt: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(20))  # typed|browser|server
    confidence: Mapped[float | None]
    audio_seconds: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="asked")  # asked|needs_confirmation|scored|skipped
    corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    repeats: Mapped[int] = mapped_column(default=0)
    correct: Mapped[bool | None]
    faculty_correct: Mapped[bool | None]
    created_at: Mapped[datetime]


# ---------------------------------------------------------------- 23 proctoring adapter
class ProctorEvent(Base, Tenanted):
    """A minimal, named exam-session event (no images, audio or video). Deleted at expires_at unless an open incident holds it."""
    __tablename__ = "proctor_event"
    attempt_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("attempt.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    blueprint_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("blueprint.id"))  # None: a topic exam
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict] = mapped_column(default=dict)
    at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)


class Incident(Base, Tenanted):
    """Opened by a person after reviewing events. Never changes marks; the learner sees it and may appeal."""
    __tablename__ = "incident"
    attempt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attempt.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    offering_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offering.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|no_issue|follow_up|appealed|closed
    summary: Mapped[str] = mapped_column(Text)
    opened_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    appeal: Mapped[dict | None]
    history: Mapped[list] = mapped_column(default=list)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    expires_at: Mapped[datetime | None] = mapped_column(index=True)


# ---------------------------------------------------------------- 24 retention
class ReviewSchedule(Base, Tenanted):
    """Spaced recall for one verified concept. Due times are the start of the learner's local day."""
    __tablename__ = "review_schedule"
    __table_args__ = (UniqueConstraint("user_id", "version_id", "node_id"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("course_version.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[str] = mapped_column(String(80))
    stage: Mapped[int] = mapped_column(default=0)
    due_at: Mapped[datetime] = mapped_column(index=True)
    pending: Mapped[dict | None]  # the recall question chosen for the current due date: {item_id, params}
    history: Mapped[list] = mapped_column(default=list)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class Reminder(Base, Tenanted):
    """One in-app reminder per schedule and due date; the unique key makes the reminder job safe to run twice."""
    __tablename__ = "reminder"
    __table_args__ = (UniqueConstraint("schedule_id", "due_at"),)
    schedule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("review_schedule.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    due_at: Mapped[datetime]
    created_at: Mapped[datetime]
    seen_at: Mapped[datetime | None]


# ---------------------------------------------------------------- 25 faculty inbox
class Intervention(Base, Tenanted):
    """A suggestion for a person to act on. Class-wide error patterns open a content review; nothing here blames a learner."""
    __tablename__ = "intervention"
    __table_args__ = (UniqueConstraint("offering_id", "key"),)
    offering_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offering.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))  # content_review|learner_support|overdue_recall
    node_id: Mapped[str | None] = mapped_column(String(80))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|done|dismissed
    note: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


# ---------------------------------------------------------------- 26 budget and management
class ProviderStatement(Base, Tenanted):
    """A provider invoice or usage statement entered by an admin. Ledger costs for that provider and month count as
    verified only when a statement matches them."""
    __tablename__ = "provider_statement"
    __table_args__ = (UniqueConstraint("tenant_id", "provider", "period", "reference"),)
    provider: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM (UTC)
    amount_paise: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    ledger_paise: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    reference: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))  # matched|mismatch
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"))


class ExternalRef(Base, Tenanted):
    """Maps an external system's id to a local row. The unique key makes repeated syncs update instead of duplicating."""
    __tablename__ = "external_ref"
    __table_args__ = (UniqueConstraint("tenant_id", "system", "kind", "external_id"), UniqueConstraint("tenant_id", "system", "kind", "local_id"))
    system: Mapped[str] = mapped_column(String(20))  # erp
    kind: Mapped[str] = mapped_column(String(20))  # person
    external_id: Mapped[str] = mapped_column(String(80))
    local_id: Mapped[uuid.UUID]
    synced_at: Mapped[datetime]


class ErpSync(Base, Tenanted):
    __tablename__ = "erp_sync"
    __table_args__ = (UniqueConstraint("tenant_id", "feed_hash"),)
    feed_hash: Mapped[str] = mapped_column(String(64))  # idempotency key: the same feed applies once
    source: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # applied
    counts: Mapped[dict] = mapped_column(default=dict)
    conflicts: Mapped[list] = mapped_column(default=list)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"))


class AiSetting(Base, Tenanted):
    """Per-institution AI settings entered on the Settings screen. Keys are encrypted (app.aiconfig); never returned."""
    __tablename__ = "ai_setting"
    __table_args__ = (UniqueConstraint("tenant_id"),)
    mode: Mapped[str] = mapped_column(String(10), default="off")  # off|fixture|live
    gemini_model: Mapped[str | None] = mapped_column(String(120))
    gemini_key: Mapped[str | None] = mapped_column(Text)  # ciphertext
    openai_model: Mapped[str | None] = mapped_column(String(120))
    openai_key: Mapped[str | None] = mapped_column(Text)  # ciphertext
    hints: Mapped[dict] = mapped_column(default=dict)  # provider -> last 4 characters of the key, for recognition only
    last_test: Mapped[dict] = mapped_column(default=dict)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("app_user.id"))
