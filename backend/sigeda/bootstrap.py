from datetime import timedelta
from io import BytesIO
import os

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session

from . import models as m, papers
from .config import ADMIN_DATABASE_URL, DEMO_MODE
from .security import Scope, password_hash
from .storage import register_document
from .workflow import business_due, today


def bootstrap():
    engine = create_engine(ADMIN_DATABASE_URL)
    password = os.environ["APP_DB_PASSWORD"]
    with engine.begin() as connection:
        quoted = connection.scalar(text("SELECT quote_literal(:password)"), {"password": password})
        exists = connection.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'sigeda_app'"))
        statement = "ALTER ROLE" if exists else "CREATE ROLE"
        connection.exec_driver_sql(f"{statement} sigeda_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {quoted}")
    command.upgrade(Config("alembic.ini"), "head")
    if DEMO_MODE:
        with Session(engine) as db, db.begin():
            if db.scalar(select(m.User.id).where(m.User.email == "jefe@sigeda.demo")) is None:
                seed(db)
            else:
                # Instalaciones demo previas a 0.2: la jefatura sintética administra cuentas.
                db.execute(update(m.User).where(m.User.email == "jefe@sigeda.demo").values(is_admin=True))
            demo_lifecycle(db)
    else:
        with Session(engine) as db:
            demo = db.scalar(select(func.count()).select_from(m.User).where(m.User.email.like("%@sigeda.demo")))
            admins = db.scalar(select(func.count()).select_from(m.User).where(m.User.is_admin, m.User.active))
        if demo:
            print("ADVERTENCIA: existen cuentas de demostración (@sigeda.demo). Desactívelas o use una base nueva.")
        if not admins:
            print("No hay cuentas de administración. Ejecute: docker compose run --rm migrate "
                  "python -m sigeda.cli create-admin --email <correo> --name \"<nombre>\"")


DEMO_PASSWORD = "SigedaDemo2026!"
DEMO_PEOPLE = {  # correo: (nombre, código CGR, carrera)
    "jefe@sigeda.demo": ("MARÍA TORRES", "CGR-DEMO-01", "ECONOMÍA"),
    "integrante@sigeda.demo": ("DIEGO SALAZAR", "CGR-DEMO-02", "CONTABILIDAD"),
    "supervisor@sigeda.demo": ("ROSA PAREDES", "CGR-DEMO-03", "DERECHO"),
}
DEMO_ROLES = {"supervisor@sigeda.demo": "supervisor", "jefe@sigeda.demo": "jefe", "integrante@sigeda.demo": "integrante"}


def demo_lifecycle(db):
    """Completa los datos de personas en instalaciones demo anteriores (idempotente)."""
    for email, (_, code, career) in DEMO_PEOPLE.items():
        db.execute(update(m.User).where(m.User.email == email, m.User.cgr_code.is_(None)).values(cgr_code=code, career=career))


def seed(db):
    """Una sola auditoría de desempeño sintética, en Ejecución, con su comisión, entregables y correspondencia C1/C2."""
    users = {}
    for email, (name, code, career) in DEMO_PEOPLE.items():
        users[email] = m.User(name=name, email=email, cgr_code=code, career=career, is_admin=email == "jefe@sigeda.demo",
                              password_hash=password_hash(DEMO_PASSWORD))
    chief = users["jefe@sigeda.demo"]
    db.add_all(users.values())
    baseline = today()
    year = baseline.year
    number = db.execute(text("""INSERT INTO audit_counters (year, last) VALUES (:year, 1)
        ON CONFLICT (year) DO UPDATE SET last = audit_counters.last + 1 RETURNING last"""), {"year": year}).scalar_one()
    audit = m.Audit(code=f"ADE-{year}-{number}", name="Gestión de la ejecución de inversiones públicas",
                    entity="Gobierno Regional de Demostración", period="2025", stage="ejecucion",
                    os_part1="OS-DEMO-0101", os_part2="OS-DEMO-0102")
    db.add(audit)
    db.flush()
    audit.created_by = chief.id
    ctx = Scope(db, audit.id, chief.id, "jefe")
    ctx.add(m.Settings)
    for email, role in DEMO_ROLES.items():
        ctx.add(m.Member, user_id=users[email].id, role=role)
        for part in (1, 2):
            ctx.add(m.CommissionHistory, part=part, user_id=users[email].id, role=role)
    ctx.add(m.Milestone, stage="planeamiento", deliverable=m.DELIVERABLES["planeamiento"], number="EP-DEMO-001-2026",
            approved_on=baseline - timedelta(days=120), notified_on=baseline - timedelta(days=118))
    ctx.add(m.Milestone, stage="planificacion", deliverable=m.DELIVERABLES["planificacion"], number="PLAN-DEMO-001-2026",
            approved_on=baseline - timedelta(days=60))

    # (asunto, numerales, cobertura esperada, parte, días atrás, respuesta)
    examples = [
        ("Ejecución de inversiones públicas", ["Informe consolidado de inversiones", "Registro de proyectos por CUI", "Contratos y adendas"],
         ("completa", "completa", "parcial"), 1, 150, "completa"),
        ("Programación y ejecución presupuestal", ["Presupuesto institucional modificado", "Reporte de ejecución mensual"],
         ("completa", "parcial"), 1, 135, "completa"),
        ("Seguimiento de metas institucionales", ["Matriz de indicadores", "Informe de cumplimiento de metas"],
         ("completa", None), 2, 12, "parcial"),
        ("Contratación de bienes y servicios", ["Plan anual de contrataciones", "Expedientes de selección"],
         (None, None), 2, 3, None),
    ]
    for index, (subject, points, expected, part, days, answer) in enumerate(examples, 1):
        issued = baseline - timedelta(days=days)
        notified = issued + timedelta(days=1)
        letter = ctx.add(m.Correspondence, direction="emitida", kind="Oficio", number=f"{index:03d}-{year}-CG/ADE",
                         issued=issued, entity=audit.entity, subject=f"Solicitud de información sobre {subject.lower()}")
        papers.assign(ctx, letter, part)
        request = ctx.add(m.Request, letter_id=letter.id, business_days=5,
                          original_due=business_due(notified, 5, []), calendar_version=1)
        ctx.add(m.Notification, request_id=request.id, effective=notified, channel="Mesa de partes", reference=f"CARGO-DEMO-{index:02d}")
        response = receipt = None
        if answer:
            response = ctx.add(m.Correspondence, direction="recibida", kind="Oficio", number=f"{index + 30:03d}-{year}-GRD",
                               issued=issued + timedelta(days=3), subject=f"Remisión de información sobre {subject.lower()}",
                               entity=audit.entity)
            papers.assign(ctx, response, part)
            receipt = ctx.add(m.Receipt, letter_id=response.id, received=issued + timedelta(days=3), channel="SGD virtual",
                              sgd_codes=[f"SGD-DEMO-{index:04d}"], completeness=answer)
            ctx.add(m.CorrespondenceLink, source_id=response.id, target_id=letter.id)
        for position, summary in enumerate(points, 1):
            item = ctx.add(m.Item, request_id=request.id, numeral=str(position), position=position,
                           text=f"Remitir {summary.lower()} del periodo auditado.")
            coverage = expected[position - 1]
            if coverage is None or response is None:
                continue
            literal = f"Documento sintético de demostración. {summary}. Periodo 2025. Proyecto de referencia CUI 2456789."
            name = f"{summary}.txt"
            document = register_document(ctx, BytesIO(literal.encode()), name, m.GROUPS[3])
            document.status = "completo"
            version = db.scalar(ctx.query(m.Version).where(m.Version.document_id == document.id))
            occurrence = ctx.add(m.Occurrence, document_id=document.id, letter_id=response.id, receipt_id=receipt.id, path=name)
            papers.assign_attachment(ctx, occurrence)
            chunk = ctx.add(m.Chunk, document_id=document.id, version_id=version.id, ordinal=1, text=literal,
                            anchor="Texto", extractor="UTF-8", extractor_version="1")
            ctx.add(m.Evidence, item_id=item.id, request_id=request.id, document_id=document.id, chunk_id=chunk.id,
                    state="confirmada", reviewer_id=chief.id, justification="Correspondencia sintética vinculada al numeral.")
            ctx.add(m.Assessment, item_id=item.id, number=1, coverage=coverage, author_id=chief.id,
                    citations=[{"document_id": document.id, "chunk_id": chunk.id}],
                    missing="Queda pendiente el anexo del periodo anterior." if coverage == "parcial" else "")


if __name__ == "__main__":
    bootstrap()
