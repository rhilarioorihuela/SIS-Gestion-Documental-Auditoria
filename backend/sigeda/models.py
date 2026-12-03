from datetime import date, datetime, timezone
from uuid import uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    JSON, BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey,
    ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now():
    return datetime.now(timezone.utc)


def identity():
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Entity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identity)


class Scoped(Entity):
    audit_id: Mapped[str] = mapped_column(ForeignKey("audits.id"), index=True)


def scoped(*constraints):
    return (UniqueConstraint("audit_id", "id"), *constraints)


def ref(column, table):
    return ForeignKeyConstraint(["audit_id", column], [f"{table}.audit_id", f"{table}.id"])


class Audit(Entity, Base):
    __tablename__ = "audits"
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(250))
    entity: Mapped[str] = mapped_column(String(250))
    period: Mapped[str] = mapped_column(String(60))
    stage: Mapped[str] = mapped_column(String(40), default="Ejecución")


class User(Entity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(250), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    password_hash: Mapped[str] = mapped_column(Text)


class Member(Scoped, Base):
    __tablename__ = "audit_members"
    __table_args__ = scoped(
        UniqueConstraint("audit_id", "user_id"),
        CheckConstraint("role IN ('jefe', 'integrante')"),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))


GROUPS = [
    "00_ENTRADA", "01_NORMATIVA_METODOLOGIA", "02_REQUERIMIENTOS_INFORMACION",
    "03_RESPUESTAS_ENTIDAD", "04_DOCUMENTOS_COMISION", "90_REVISAR",
    "99_CONTROL_PROCESAMIENTOS",
]


class Settings(Scoped, Base):
    __tablename__ = "audit_settings"
    __table_args__ = scoped(UniqueConstraint("audit_id"))
    holidays: Mapped[list] = mapped_column(JSON, default=list)
    calendar_version: Mapped[int] = mapped_column(Integer, default=1)
    groups: Mapped[list] = mapped_column(JSON, default=lambda: GROUPS.copy())
    drive_root: Mapped[str | None] = mapped_column(String(150))
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class Correspondence(Scoped, Base):
    __tablename__ = "correspondence"
    __table_args__ = scoped(CheckConstraint("direction IN ('emitida', 'recibida')"))
    direction: Mapped[str] = mapped_column(String(10), index=True)
    kind: Mapped[str] = mapped_column(String(60))
    number: Mapped[str | None] = mapped_column(String(120), index=True)
    issued: Mapped[date | None] = mapped_column(Date)
    entity: Mapped[str] = mapped_column(String(250))
    subject: Mapped[str] = mapped_column(String(350))
    paper_code: Mapped[str | None] = mapped_column(String(80), index=True)
    unit: Mapped[str | None] = mapped_column(String(250))
    reference: Mapped[str | None] = mapped_column(String(250))
    comment: Mapped[str] = mapped_column(Text, default="")


class CorrespondenceLink(Scoped, Base):
    __tablename__ = "correspondence_links"
    __table_args__ = scoped(
        ref("source_id", "correspondence"), ref("target_id", "correspondence"),
        UniqueConstraint("audit_id", "source_id", "target_id", "kind"),
    )
    source_id: Mapped[str] = mapped_column(String(36))
    target_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(40), default="responde")


class Request(Scoped, Base):
    __tablename__ = "requests"
    __table_args__ = scoped(ref("letter_id", "correspondence"))
    letter_id: Mapped[str] = mapped_column(String(36))
    legacy_code: Mapped[str | None] = mapped_column(String(80))
    business_days: Mapped[int] = mapped_column(Integer, default=5)
    explicit_due: Mapped[date | None] = mapped_column(Date)
    original_due: Mapped[date | None] = mapped_column(Date)
    calendar_version: Mapped[int | None] = mapped_column(Integer)


class Item(Scoped, Base):
    __tablename__ = "request_items"
    __table_args__ = scoped(
        ref("request_id", "requests"),
        UniqueConstraint("audit_id", "request_id", "id"),
        ForeignKeyConstraint(
            ["audit_id", "request_id", "parent_id"],
            ["request_items.audit_id", "request_items.request_id", "request_items.id"],
        ),
        UniqueConstraint("audit_id", "request_id", "numeral"),
    )
    request_id: Mapped[str] = mapped_column(String(36), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(36))
    numeral: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, default=0)
    revisions: Mapped[list] = mapped_column(JSON, default=list)


class ItemRequirement(Scoped, Base):
    __tablename__ = "item_requirements"
    __table_args__ = scoped(ref("item_id", "request_items"))
    item_id: Mapped[str] = mapped_column(String(36), index=True)
    text: Mapped[str] = mapped_column(Text)


class Document(Scoped, Base):
    __tablename__ = "documents"
    __table_args__ = scoped(UniqueConstraint("audit_id", "sha256"))
    name: Mapped[str] = mapped_column(String(250))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(100))
    group: Mapped[str] = mapped_column(String(80))
    code: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="pendiente")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Version(Scoped, Base):
    __tablename__ = "document_versions"
    __table_args__ = scoped(
        ref("document_id", "documents"), UniqueConstraint("audit_id", "document_id", "id"),
        UniqueConstraint("audit_id", "document_id", "number"),
    )
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    number: Mapped[int] = mapped_column(Integer, default=1)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(20), default="local")
    drive_revision: Mapped[str | None] = mapped_column(String(120))


class Notification(Scoped, Base):
    __tablename__ = "notifications"
    __table_args__ = scoped(
        ref("request_id", "requests"), ref("document_id", "documents"),
        UniqueConstraint("audit_id", "request_id"),
    )
    request_id: Mapped[str] = mapped_column(String(36))
    document_id: Mapped[str | None] = mapped_column(String(36))
    effective: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(60))
    reference: Mapped[str] = mapped_column(String(150), default="")
    revisions: Mapped[list] = mapped_column(JSON, default=list)


class Extension(Scoped, Base):
    __tablename__ = "deadline_extensions"
    __table_args__ = scoped(ref("request_id", "requests"))
    request_id: Mapped[str] = mapped_column(String(36), index=True)
    reference: Mapped[str] = mapped_column(String(150))
    decision: Mapped[str] = mapped_column(String(20))
    effective: Mapped[date | None] = mapped_column(Date)
    granted_due: Mapped[date | None] = mapped_column(Date)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Receipt(Scoped, Base):
    __tablename__ = "receipts"
    __table_args__ = scoped(ref("letter_id", "correspondence"))
    letter_id: Mapped[str] = mapped_column(String(36), index=True)
    received: Mapped[date | None] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(60))
    sgd_codes: Mapped[list] = mapped_column(JSON, default=list)
    completeness: Mapped[str] = mapped_column(String(20), default="parcial")


class Package(Scoped, Base):
    __tablename__ = "packages"
    __table_args__ = scoped(ref("document_id", "documents"))
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    code: Mapped[str | None] = mapped_column(String(80))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Occurrence(Scoped, Base):
    __tablename__ = "document_occurrences"
    __table_args__ = scoped(
        ref("document_id", "documents"), ref("letter_id", "correspondence"),
        ref("receipt_id", "receipts"), ref("package_id", "packages"),
        UniqueConstraint("audit_id", "package_id", "path"),
    )
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    letter_id: Mapped[str | None] = mapped_column(String(36))
    receipt_id: Mapped[str | None] = mapped_column(String(36))
    package_id: Mapped[str | None] = mapped_column(String(36))
    path: Mapped[str] = mapped_column(Text)


class Job(Scoped, Base):
    __tablename__ = "jobs"
    __table_args__ = scoped(
        ref("document_id", "documents"), ref("package_id", "packages"),
        ref("occurrence_id", "document_occurrences"), UniqueConstraint("audit_id", "occurrence_id"),
    )
    document_id: Mapped[str] = mapped_column(String(36))
    occurrence_id: Mapped[str] = mapped_column(String(36))
    package_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20), default="pendiente")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Chunk(Scoped, Base):
    __tablename__ = "document_chunks"
    __table_args__ = scoped(
        ForeignKeyConstraint(
            ["audit_id", "document_id", "version_id"],
            ["document_versions.audit_id", "document_versions.document_id", "document_versions.id"],
        ),
        UniqueConstraint("audit_id", "version_id", "ordinal"),
        UniqueConstraint("audit_id", "document_id", "id"),
    )
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    version_id: Mapped[str] = mapped_column(String(36))
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    anchor: Mapped[str] = mapped_column(String(300))
    extractor: Mapped[str] = mapped_column(String(60))
    extractor_version: Mapped[str] = mapped_column(String(30))
    method: Mapped[str] = mapped_column(String(20), default="digital")
    quality: Mapped[str | None] = mapped_column(String(30))


class Embedding(Scoped, Base):
    __tablename__ = "chunk_embeddings"
    __table_args__ = scoped(
        ref("chunk_id", "document_chunks"),
        UniqueConstraint("audit_id", "chunk_id", "model", "model_version", "dimension"),
        CheckConstraint("dimension = 1536"),
    )
    chunk_id: Mapped[str] = mapped_column(String(36), index=True)
    model: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(80), default="1")
    dimension: Mapped[int] = mapped_column(Integer, default=1536)
    vector: Mapped[list] = mapped_column(VECTOR(1536))


class Evidence(Scoped, Base):
    __tablename__ = "request_item_evidence"
    __table_args__ = scoped(
        ref("item_id", "request_items"), ref("request_id", "requests"),
        ForeignKeyConstraint(
            ["audit_id", "request_id", "item_id"],
            ["request_items.audit_id", "request_items.request_id", "request_items.id"],
        ),
        ref("document_id", "documents"),
        ForeignKeyConstraint(
            ["audit_id", "document_id", "chunk_id"],
            ["document_chunks.audit_id", "document_chunks.document_id", "document_chunks.id"],
        ),
    )
    item_id: Mapped[str | None] = mapped_column(String(36), index=True)
    request_id: Mapped[str] = mapped_column(String(36), index=True)
    document_id: Mapped[str] = mapped_column(String(36))
    chunk_id: Mapped[str | None] = mapped_column(String(36))
    source: Mapped[str] = mapped_column(String(30), default="manual")
    justification: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(20), default="propuesta")
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Assessment(Scoped, Base):
    __tablename__ = "coverage_assessments"
    __table_args__ = scoped(
        ref("item_id", "request_items"), UniqueConstraint("audit_id", "item_id", "number"),
    )
    item_id: Mapped[str] = mapped_column(String(36), index=True)
    number: Mapped[int] = mapped_column(Integer)
    coverage: Mapped[str] = mapped_column(String(30))
    missing: Mapped[str] = mapped_column(Text, default="")
    limitations: Mapped[str] = mapped_column(Text, default="")
    citations: Mapped[list] = mapped_column(JSON, default=list)
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    origin: Mapped[str] = mapped_column(String(30), default="manual")
    stale: Mapped[bool] = mapped_column(Boolean, default=False)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ImportBatch(Scoped, Base):
    __tablename__ = "import_batches"
    __table_args__ = scoped(UniqueConstraint("audit_id", "kind", "sha256"))
    kind: Mapped[str] = mapped_column(String(25))
    sha256: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(250))
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ImportRow(Scoped, Base):
    __tablename__ = "import_rows"
    __table_args__ = scoped(
        ref("batch_id", "import_batches"), UniqueConstraint("audit_id", "batch_id", "sheet", "row"),
    )
    batch_id: Mapped[str] = mapped_column(String(36), index=True)
    sheet: Mapped[str] = mapped_column(String(100))
    row: Mapped[int] = mapped_column(Integer)
    values: Mapped[dict] = mapped_column(JSON)
    issues: Mapped[list] = mapped_column(JSON, default=list)
    proposed: Mapped[dict] = mapped_column(JSON, default=dict)


class AuditLog(Scoped, Base):
    __tablename__ = "audit_logs"
    __table_args__ = scoped()
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(36))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
