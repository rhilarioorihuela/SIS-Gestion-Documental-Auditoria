from datetime import date, datetime, timezone
from uuid import uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey,
    ForeignKeyConstraint, Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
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
    stage: Mapped[str] = mapped_column(String(40), default="por_iniciar")
    os_part1: Mapped[str | None] = mapped_column(String(60))
    os_part2: Mapped[str | None] = mapped_column(String(60))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_by: Mapped[str | None] = mapped_column(String(36))


# Etapas de la auditoría de desempeño, en orden. La Parte 1 es el Estudio Previo.
STAGES = ("por_iniciar", "planeamiento", "planificacion", "ejecucion", "elaboracion_informe", "concluida")
STAGE_LABELS = {
    "por_iniciar": "Por iniciar", "planeamiento": "Planeamiento", "planificacion": "Planificación",
    "ejecucion": "Ejecución", "elaboracion_informe": "Elaboración de Informe", "concluida": "Concluida",
}
# Entregable que cierra cada etapa.
DELIVERABLES = {
    "planeamiento": "Estudio Previo", "planificacion": "Plan de Auditoría",
    "ejecucion": "Informe Preliminar", "elaboracion_informe": "Informe de Auditoría",
}
ROLES = ("supervisor", "jefe", "integrante")
MAX_MEMBERS = 4


def stage_part(stage):
    return 1 if stage in ("por_iniciar", "planeamiento") else 2


class AuditCounter(Base):
    __tablename__ = "audit_counters"
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer)


class User(Entity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(250), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    password_hash: Mapped[str] = mapped_column(Text)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_version: Mapped[int] = mapped_column(Integer, default=1)
    password_changed: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    cgr_code: Mapped[str | None] = mapped_column(String(30))
    career: Mapped[str | None] = mapped_column(String(150))
    birth_date: Mapped[date | None] = mapped_column(Date)
    phone: Mapped[str | None] = mapped_column(String(30))


PRIVATE_USER_FIELDS = ("password_hash", "failed_attempts", "locked_until", "token_version")
# Datos personales opcionales: solo jefatura, supervisión y administración.
PERSONAL_FIELDS = ("birth_date", "phone")


class SecurityEvent(Entity, Base):
    """Bitácora global de autenticación y administración de cuentas (solo inserción)."""

    __tablename__ = "security_events"
    user_id: Mapped[str | None] = mapped_column(String(36))
    email: Mapped[str | None] = mapped_column(String(250))
    event: Mapped[str] = mapped_column(String(60))
    ip: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Member(Scoped, Base):
    __tablename__ = "audit_members"
    __table_args__ = scoped(
        UniqueConstraint("audit_id", "user_id"),
        CheckConstraint("role IN ('supervisor', 'jefe', 'integrante')"),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CommissionHistory(Scoped, Base):
    """Composición de la comisión registrada para cada parte de la auditoría."""

    __tablename__ = "commission_history"
    __table_args__ = scoped(UniqueConstraint("audit_id", "part", "user_id"))
    part: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(20))
    recorded: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    recorded_by: Mapped[str | None] = mapped_column(String(36))


class Milestone(Scoped, Base):
    """Entregable aprobado que cierra una etapa."""

    __tablename__ = "audit_milestones"
    __table_args__ = scoped(
        UniqueConstraint("audit_id", "stage"),
        ref("document_id", "documents"), ref("notification_document_id", "documents"),
    )
    stage: Mapped[str] = mapped_column(String(30))
    deliverable: Mapped[str] = mapped_column(String(40))
    number: Mapped[str | None] = mapped_column(String(120))
    approved_on: Mapped[date] = mapped_column(Date)
    document_id: Mapped[str | None] = mapped_column(String(36))
    notified_on: Mapped[date | None] = mapped_column(Date)
    notification_document_id: Mapped[str | None] = mapped_column(String(36))
    notes: Mapped[str] = mapped_column(Text, default="")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_by: Mapped[str | None] = mapped_column(String(36))


GROUPS = [
    "00_ENTRADA", "01_NORMATIVA_METODOLOGIA", "02_REQUERIMIENTOS_INFORMACION",
    "03_RESPUESTAS_ENTIDAD", "04_DOCUMENTOS_COMISION", "90_REVISAR",
    "99_CONTROL_PROCESAMIENTOS",
]


class Settings(Scoped, Base):
    __tablename__ = "audit_settings"
    __table_args__ = scoped(UniqueConstraint("audit_id"))
    holidays: Mapped[list] = mapped_column(JSONB, default=list)
    calendar_version: Mapped[int] = mapped_column(Integer, default=1)
    groups: Mapped[list] = mapped_column(JSONB, default=lambda: GROUPS.copy())
    drive_root: Mapped[str | None] = mapped_column(String(150))
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Región de la entidad: sus feriados regionales también se descuentan de los plazos.
    region: Mapped[str | None] = mapped_column(String(60))
    # Huella del calendario con el que se calcularon los vencimientos (se recalculan si cambia).
    calendar_key: Mapped[str | None] = mapped_column(String(64))


HOLIDAY_KINDS = ("feriado", "no_laborable")


class Holiday(Entity, Base):
    """Feriados y días no laborables compartidos por todas las auditorías (región vacía = nacional)."""

    __tablename__ = "holidays"
    __table_args__ = (CheckConstraint("kind IN ('feriado', 'no_laborable')"),)
    day: Mapped[date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(150))
    kind: Mapped[str] = mapped_column(String(20), default="feriado")
    region: Mapped[str | None] = mapped_column(String(60))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[str | None] = mapped_column(String(36))


LINK_KINDS = ("responde", "complementa", "solicita_ampliacion", "concede_ampliacion", "adjunta", "reitera", "referencia")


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
    reference: Mapped[str | None] = mapped_column(Text)  # completa, tal como figura (migración 0018)
    comment: Mapped[str] = mapped_column(Text, default="")
    created: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=now)
    created_by: Mapped[str | None] = mapped_column(String(36))
    # Código C de papeles de trabajo: C1 (emitido) o C2 (recibido) . parte . correlativo.
    part: Mapped[int | None] = mapped_column(Integer)
    seq: Mapped[int | None] = mapped_column(Integer)
    legacy_paper_code: Mapped[str | None] = mapped_column(String(80))
    annulled: Mapped[bool] = mapped_column(Boolean, default=False)
    annulled_code: Mapped[str | None] = mapped_column(String(40))
    annulled_reason: Mapped[str | None] = mapped_column(Text)
    annulled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    annulled_by: Mapped[str | None] = mapped_column(String(36))
    # Tipo de oficio emitido: requerimiento, ampliacion (de plazo), comunicacion (o coordinación), acreditacion u otro.
    letter_type: Mapped[str | None] = mapped_column(String(30))
    letter_type_other: Mapped[str | None] = mapped_column(String(120))  # qué tipo es, si letter_type es «otro»
    recipient_name: Mapped[str | None] = mapped_column(String(250))
    recipient_role: Mapped[str | None] = mapped_column(String(250))


LETTER_TYPES = ("requerimiento", "ampliacion", "comunicacion", "acreditacion", "otro")


class LetterDraft(Scoped, Base):
    """Documento subido y propuesta de registro (IA o manual) pendiente de revisión del auditor."""

    __tablename__ = "letter_drafts"
    __table_args__ = scoped(ref("document_id", "documents"), ref("letter_id", "correspondence"))
    document_id: Mapped[str] = mapped_column(String(36))
    direction: Mapped[str] = mapped_column(String(10), default="emitida")
    # Anexos de un envío recibido, en el orden en que tomarán su código: [{document_id, name, size, duplicate_of}].
    attachments: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="lista")
    source: Mapped[str] = mapped_column(String(20), default="manual")
    proposal: Mapped[dict] = mapped_column(JSONB, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str | None] = mapped_column(String(60))
    usage: Mapped[dict] = mapped_column(JSONB, default=dict)
    letter_id: Mapped[str | None] = mapped_column(String(36))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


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
    revisions: Mapped[list] = mapped_column(JSONB, default=list)
    description: Mapped[str | None] = mapped_column(Text)
    legacy_status: Mapped[str | None] = mapped_column(String(40))
    # Punto de un reiterativo: el punto del oficio reiterado que repite (migración 0015).
    reiterates_item_id: Mapped[str | None] = mapped_column(String(36))


class ItemRequirement(Scoped, Base):
    __tablename__ = "item_requirements"
    __table_args__ = scoped(ref("item_id", "request_items"))
    item_id: Mapped[str] = mapped_column(String(36), index=True)
    text: Mapped[str] = mapped_column(Text)


DOCUMENT_STATES = ("pendiente", "procesando", "completo", "parcial", "error", "historico")


class Document(Scoped, Base):
    __tablename__ = "documents"
    __table_args__ = scoped(UniqueConstraint("audit_id", "sha256"))
    name: Mapped[str] = mapped_column(String(250))
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(100))
    group: Mapped[str] = mapped_column(String(80))
    code: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="pendiente")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    origin: Mapped[str] = mapped_column(String(20), default="carga")
    kind: Mapped[str | None] = mapped_column(String(160))
    doc_number: Mapped[str | None] = mapped_column(String(250))
    doc_date: Mapped[date | None] = mapped_column(Date)
    issuer: Mapped[str | None] = mapped_column(String(250))
    period: Mapped[str | None] = mapped_column(String(120))  # periodo que cubre el contenido (migración 0022)
    description: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[str | None] = mapped_column(String(36))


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
    revisions: Mapped[list] = mapped_column(JSONB, default=list)


class Extension(Scoped, Base):
    __tablename__ = "deadline_extensions"
    __table_args__ = scoped(ref("request_id", "requests"), ref("letter_id", "correspondence"))
    request_id: Mapped[str] = mapped_column(String(36), index=True)
    reference: Mapped[str] = mapped_column(String(150))
    decision: Mapped[str] = mapped_column(String(20))
    effective: Mapped[date | None] = mapped_column(Date)
    granted_due: Mapped[date | None] = mapped_column(Date)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Ampliación concedida con un oficio emitido: días hábiles contados desde el día siguiente a base_due
    # (el vencimiento vigente antes de esta ampliación). Las registradas a mano solo traen granted_due.
    letter_id: Mapped[str | None] = mapped_column(String(36))
    days: Mapped[int | None] = mapped_column(Integer)
    requested_days: Mapped[int | None] = mapped_column(Integer)
    base_due: Mapped[date | None] = mapped_column(Date)


GRANTS = ("concedida", "parcial")  # decisiones que otorgan un nuevo vencimiento


class Receipt(Scoped, Base):
    __tablename__ = "receipts"
    __table_args__ = scoped(ref("letter_id", "correspondence"))
    letter_id: Mapped[str] = mapped_column(String(36), index=True)
    received: Mapped[date | None] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(60))
    sgd_codes: Mapped[list] = mapped_column(JSONB, default=list)
    completeness: Mapped[str] = mapped_column(String(20), default="parcial")


class Package(Scoped, Base):
    __tablename__ = "packages"
    __table_args__ = scoped(ref("document_id", "documents"))
    document_id: Mapped[str | None] = mapped_column(String(36), index=True)
    code: Mapped[str | None] = mapped_column(String(80))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    name: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str | None] = mapped_column(String(20))
    source_path: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))
    legacy_status: Mapped[str | None] = mapped_column(String(40))
    observation: Mapped[str | None] = mapped_column(Text)
    run_id: Mapped[str | None] = mapped_column(String(36))


class Occurrence(Scoped, Base):
    __tablename__ = "document_occurrences"
    __table_args__ = scoped(
        ref("document_id", "documents"), ref("letter_id", "correspondence"),
        ref("receipt_id", "receipts"), ref("package_id", "packages"), ref("complements_id", "document_occurrences"),
        UniqueConstraint("audit_id", "package_id", "path"),
    )
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    letter_id: Mapped[str | None] = mapped_column(String(36))
    receipt_id: Mapped[str | None] = mapped_column(String(36))
    package_id: Mapped[str | None] = mapped_column(String(36))
    path: Mapped[str] = mapped_column(Text)
    legacy_code: Mapped[str | None] = mapped_column(String(40))
    organized_path: Mapped[str | None] = mapped_column(Text)
    legacy_status: Mapped[str | None] = mapped_column(String(40))
    observation: Mapped[str | None] = mapped_column(Text)
    # Archivo de una comunicación: <código C de la comunicación>.<m> (cuarto nivel).
    seq: Mapped[int | None] = mapped_column(Integer)
    paper_code: Mapped[str | None] = mapped_column(String(40))
    annulled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Archivo del mismo documento que este anexo amplía o detalla (por ejemplo, el documento principal).
    complements_id: Mapped[str | None] = mapped_column(String(36))


JOB_STATES = ("pendiente", "procesando", "completo", "parcial", "error", "cancelado")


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
    errors: Mapped[list] = mapped_column(JSONB, default=list)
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


EVIDENCE_STATES = ("propuesta", "importada", "confirmada", "rechazada")
RELATION_TYPES = ("DIRECTA", "PARCIAL", "COMPLEMENTARIA", "REFERENCIAL", "NO_DETERMINADA")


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
    relation_type: Mapped[str | None] = mapped_column(String(30))
    confidence: Mapped[str | None] = mapped_column(String(10))
    covers: Mapped[str | None] = mapped_column(Text)  # qué parte de lo pedido cubre el archivo (migración 0022)
    legacy_code: Mapped[str | None] = mapped_column(String(40))
    legacy_type: Mapped[str | None] = mapped_column(String(40))
    legacy_state: Mapped[str | None] = mapped_column(String(40))


COVERAGE = ("completa", "parcial", "sin_evidencia", "no_evaluable", "no_aplicable_propuesta")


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
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    origin: Mapped[str] = mapped_column(String(30), default="manual")
    stale: Mapped[bool] = mapped_column(Boolean, default=False)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProcessingRun(Scoped, Base):
    """Procesamientos históricos (PRC) y futuros lotes de ingesta."""

    __tablename__ = "processing_runs"
    __table_args__ = scoped(UniqueConstraint("audit_id", "code"))
    code: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str | None] = mapped_column(String(60))
    started: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    origin_code: Mapped[str | None] = mapped_column(String(60))
    rules_version: Mapped[str | None] = mapped_column(String(250))
    status: Mapped[str | None] = mapped_column(String(40))
    backup_location: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    counts: Mapped[dict] = mapped_column(JSONB, default=dict)


class ImportBatch(Scoped, Base):
    __tablename__ = "import_batches"
    __table_args__ = scoped(UniqueConstraint("audit_id", "kind", "sha256"))
    kind: Mapped[str] = mapped_column(String(25))
    sha256: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(250))
    counts: Mapped[dict] = mapped_column(JSONB, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ImportRow(Scoped, Base):
    __tablename__ = "import_rows"
    __table_args__ = scoped(
        ref("batch_id", "import_batches"), UniqueConstraint("audit_id", "batch_id", "sheet", "row"),
    )
    batch_id: Mapped[str] = mapped_column(String(36), index=True)
    sheet: Mapped[str] = mapped_column(String(100))
    row: Mapped[int] = mapped_column(Integer)
    values: Mapped[dict] = mapped_column(JSONB)
    issues: Mapped[list] = mapped_column(JSONB, default=list)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    proposed: Mapped[dict] = mapped_column(JSONB, default=dict)


LEGACY_KINDS = ("PKG", "D", "REQ", "REL", "PRC")


class LegacyCode(Scoped, Base):
    """Correspondencia permanente entre códigos históricos y entidades internas."""

    __tablename__ = "legacy_codes"
    __table_args__ = scoped(
        UniqueConstraint("audit_id", "kind", "code"),
        CheckConstraint("kind IN ('PKG', 'D', 'REQ', 'REL', 'PRC')"),
    )
    kind: Mapped[str] = mapped_column(String(5))
    code: Mapped[str] = mapped_column(String(80))
    entity_table: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[str] = mapped_column(String(36))
    batch_id: Mapped[str | None] = mapped_column(String(36))
    row: Mapped[int | None] = mapped_column(Integer)


class AuditLog(Scoped, Base):
    __tablename__ = "audit_logs"
    __table_args__ = scoped()
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(36))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)


class AISession(Scoped, Base):
    """Acceso de una IA externa (MCP): solo lectura y propuestas de evaluación (migraciones 0016 y 0017).

    Sin letter_id es la conexión permanente de la auditoría (una sola, dirección fija, se pausa con revoked); con
    letter_id es un acceso temporal a un pedido (forma anterior, ya no se abren nuevos)."""

    __tablename__ = "ai_sessions"
    __table_args__ = scoped(ref("letter_id", "correspondence"))
    letter_id: Mapped[str | None] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(120), default="")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    key_version: Mapped[int] = mapped_column(Integer, default=1)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    last_used: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    calls: Mapped[int] = mapped_column(Integer, default=0)


class AssessmentProposal(Scoped, Base):
    """Evaluación de un punto propuesta por la IA externa (o pegada del paquete); el auditor la acepta o descarta."""

    __tablename__ = "assessment_proposals"
    __table_args__ = scoped(ref("item_id", "request_items"), ref("session_id", "ai_sessions"))
    item_id: Mapped[str] = mapped_column(String(36), index=True)
    session_id: Mapped[str | None] = mapped_column(String(36))
    origin: Mapped[str] = mapped_column(String(20), default="mcp")
    coverage: Mapped[str] = mapped_column(String(30))
    missing: Mapped[str] = mapped_column(Text, default="")
    limitations: Mapped[str] = mapped_column(Text, default="")
    reasoning: Mapped[str] = mapped_column(Text, default="")
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    state: Mapped[str] = mapped_column(String(20), default="propuesta")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assessment_id: Mapped[str | None] = mapped_column(String(36))


class ExchangeRate(Base):
    """Tipo de cambio SBS venta (S/ por US$) publicado por el BCRP, por día hábil. Dato público, sin auditoría."""

    __tablename__ = "exchange_rates"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    rate: Mapped[float] = mapped_column(Numeric(8, 4))
    source: Mapped[str] = mapped_column(String(80), default="BCRP PD04640PD")
    fetched: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AIUsage(Scoped, Base):
    """Costo de cada consulta a Claude (solo inserción; la administración la lee en «Costos de IA»). Migración 0019."""

    __tablename__ = "ai_usage"
    __table_args__ = scoped()
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    action: Mapped[str] = mapped_column(String(40))
    document_id: Mapped[str | None] = mapped_column(String(36))
    document: Mapped[str] = mapped_column(String(300), default="")
    pages: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(String(60), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)   # incluidos en input_tokens, con otra tarifa
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 6), default=0)
    request_id: Mapped[str | None] = mapped_column(String(120))
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(String(300), default="")


class CorrectionRequest(Scoped, Base):
    """Pedido de un integrante para que jefatura o supervisión corrija un documento registrado. Migración 0020."""

    __tablename__ = "correction_requests"
    __table_args__ = scoped(ref("letter_id", "correspondence"))
    letter_id: Mapped[str] = mapped_column(String(36))
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pendiente")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    resolved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    resolved: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution: Mapped[str] = mapped_column(Text, default="")


class AuditQuestion(Scoped, Base):
    """Pregunta de auditoría: lo que propuso Claude a partir del índice y los documentos que eligió el auditor. Migración 0023."""

    __tablename__ = "audit_questions"
    __table_args__ = (*scoped(), UniqueConstraint("audit_id", "number"))
    number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    hints: Mapped[str] = mapped_column(Text, default="")
    analysis: Mapped[dict | None] = mapped_column(JSONB)
    selection: Mapped[list] = mapped_column(JSONB, default=list)
    index_version: Mapped[str | None] = mapped_column(String(20))
    usage: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    analyzed: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class BoardPart(Scoped, Base):
    """Parte del entregable de una etapa: peso, responsable, fechas y avance. Migración 0024."""

    __tablename__ = "board_parts"
    __table_args__ = scoped()
    stage: Mapped[str] = mapped_column(String(40))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    weight: Mapped[float] = mapped_column(Numeric(5, 2, asdecimal=False), default=0)
    responsible_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    start: Mapped[date | None] = mapped_column(Date)
    end: Mapped[date | None] = mapped_column(Date)
    first_start: Mapped[date | None] = mapped_column(Date)  # Fechas del plan inicial: no cambian al reprogramar.
    first_end: Mapped[date | None] = mapped_column(Date)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    started: Mapped[bool] = mapped_column(Boolean, default=False)
    observed: Mapped[bool] = mapped_column(Boolean, default=False)
    validated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class BoardTask(Scoped, Base):
    """Tarea de una persona dentro de una parte: mide su cumplimiento y no cambia el avance de la parte."""

    __tablename__ = "board_tasks"
    __table_args__ = scoped(ref("part_id", "board_parts"))
    part_id: Mapped[str] = mapped_column(String(36), index=True)
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(500))
    assignee_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    start: Mapped[date | None] = mapped_column(Date)
    end: Mapped[date | None] = mapped_column(Date)
    done_on: Mapped[date | None] = mapped_column(Date)
    done_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class BoardEntry(Scoped, Base):
    """Bitácora de una parte: avance diario, revisión de pares, observación, conformidad y reprogramación."""

    __tablename__ = "board_entries"
    __table_args__ = scoped(ref("part_id", "board_parts"))
    part_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    day: Mapped[date] = mapped_column(Date)
    progress: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    limitation: Mapped[str] = mapped_column(Text, default="")
    resolution: Mapped[str] = mapped_column(Text, default="")  # Decisión sobre la limitación o atención del comentario.
    resolved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
