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


DEMO_PEOPLE = {
    "jefe@sigeda.demo": ("CGR-DEMO-01", "Economía"),
    "integrante@sigeda.demo": ("CGR-DEMO-02", "Contabilidad"),
    "supervisor@sigeda.demo": ("CGR-DEMO-03", "Derecho"),
}


def demo_lifecycle(db):
    """Datos sintéticos del ciclo de auditoría (idempotente): personas, supervisión y entregables."""
    if db.scalar(select(m.User.id).where(m.User.email == "supervisor@sigeda.demo")) is None:
        db.add(m.User(name="Rosa Paredes", email="supervisor@sigeda.demo", password_hash=password_hash("SigedaDemo2026!")))
        db.flush()
    for email, (code, career) in DEMO_PEOPLE.items():
        db.execute(update(m.User).where(m.User.email == email, m.User.cgr_code.is_(None)).values(cgr_code=code, career=career))
    pilot = db.scalar(select(m.Audit).where(m.Audit.code == "AUD-001"))
    if pilot is None or db.scalar(select(m.Milestone.id).where(m.Milestone.audit_id == pilot.id)):
        return
    users = {user.email: user for user in db.scalars(select(m.User).where(m.User.email.in_(DEMO_PEOPLE)))}
    ctx = Scope(db, pilot.id, users["jefe@sigeda.demo"].id, "jefe")
    members = {member.user_id for member in db.scalars(ctx.query(m.Member))}
    roles = [("supervisor@sigeda.demo", "supervisor"), ("jefe@sigeda.demo", "jefe"), ("integrante@sigeda.demo", "integrante")]
    for email, role in roles:
        if users[email].id not in members:
            ctx.add(m.Member, user_id=users[email].id, role=role)
        for part in (1, 2):
            ctx.add(m.CommissionHistory, part=part, user_id=users[email].id, role=role)
    pilot.stage, pilot.os_part1, pilot.os_part2 = "ejecucion", "OS-DEMO-0101", "OS-DEMO-0102"
    start = today() - timedelta(days=90)
    ctx.add(m.Milestone, stage="planeamiento", deliverable=m.DELIVERABLES["planeamiento"], number="EP-DEMO-001-2026",
            approved_on=start, notified_on=start + timedelta(days=2))
    ctx.add(m.Milestone, stage="planificacion", deliverable=m.DELIVERABLES["planificacion"], number="PLAN-DEMO-001-2026",
            approved_on=start + timedelta(days=40))


def seed(db):
    chief = m.User(name="María Torres", email="jefe@sigeda.demo", password_hash=password_hash("SigedaDemo2026!"),
                   is_admin=True)
    examiner = m.User(name="Diego Salazar", email="integrante@sigeda.demo", password_hash=password_hash("SigedaDemo2026!"))
    pilot = m.Audit(code="AUD-001", name="Auditoría de desempeño", entity="Gobierno Regional de Demostración", period="2025–2026")
    secondary = m.Audit(code="AUD-002", name="Auditoría de gestión administrativa", entity="Municipalidad de Demostración", period="2026")
    db.add_all([chief, examiner, pilot, secondary])
    db.flush()
    ctx = Scope(db, pilot.id, chief.id, "jefe")
    ctx.add(m.Member, user_id=chief.id, role="jefe")
    ctx.add(m.Settings)
    other = Scope(db, secondary.id, examiner.id, "integrante")
    other.add(m.Member, user_id=examiner.id, role="integrante")
    other.add(m.Settings)

    examples = [
        ("Ejecución de inversiones públicas", ["Informe consolidado de inversiones", "Registro de proyectos por CUI", "Contratos y adendas", "Informes de supervisión"]),
        ("Programación y ejecución presupuestal", ["Presupuesto institucional modificado", "Reporte de ejecución mensual", "Conciliación presupuestaria"]),
        ("Seguimiento de metas institucionales", ["Matriz de indicadores", "Informe de cumplimiento de metas", "Actas de seguimiento"]),
        ("Contratación de bienes y servicios", ["Plan anual de contrataciones", "Expedientes de selección", "Conformidades de servicios", "Órdenes de compra"]),
    ]
    expected = [
        ("completa", "completa", "parcial", "sin_evidencia"),
        ("completa", "parcial", None),
        ("completa", "no_evaluable", None),
        ("completa", "parcial", None, None),
    ]
    baseline = today()
    for index, (subject, points) in enumerate(examples, 1):
        issued = baseline - timedelta(days=[14, 10, 5, 2][index - 1])
        notified = issued + timedelta(days=1)
        letter = ctx.add(m.Correspondence, direction="emitida", kind="Oficio", number=f"{index:03d}-2026-SIGEDA",
                         issued=issued, entity=pilot.entity, subject=subject)
        papers.assign(ctx, letter, 1, index)
        request = ctx.add(m.Request, letter_id=letter.id, business_days=5,
                          original_due=business_due(notified, 5, []), calendar_version=1)
        ctx.add(m.Notification, request_id=request.id, effective=notified, channel="Mesa de partes", reference=f"CARGO-DEMO-{index:02d}")
        response = ctx.add(m.Correspondence, direction="recibida", kind="Oficio", number=f"{index + 30:03d}-2026-GRD",
                           issued=issued + timedelta(days=2), subject=f"Remisión de información sobre {subject.lower()}", entity=pilot.entity)
        papers.assign(ctx, response, 1, index)
        receipt = ctx.add(m.Receipt, letter_id=response.id, received=issued + timedelta(days=2), channel="SGD virtual",
                          sgd_codes=[f"SGD-DEMO-{index:04d}"])
        ctx.add(m.CorrespondenceLink, source_id=response.id, target_id=letter.id)
        for position, summary in enumerate(points, 1):
            item = ctx.add(m.Item, request_id=request.id, numeral=str(position), position=position,
                           text=f"Remitir {summary.lower()} del periodo de auditoría.")
            coverage = expected[index - 1][position - 1]
            if coverage is None:
                continue
            citations = []
            if coverage in ("completa", "parcial"):
                literal = f"Documento sintético de demostración. {summary}. Periodo 2025–2026. Proyecto de referencia CUI 2456789."
                name = f"{summary}.txt"
                document = register_document(ctx, BytesIO(literal.encode()), name, m.GROUPS[3])
                document.code = f"D-DEMO-{index:02d}{position:02d}"
                document.status = "completo"
                version = db.scalar(ctx.query(m.Version).where(m.Version.document_id == document.id))
                ctx.add(m.Occurrence, document_id=document.id, letter_id=response.id, receipt_id=receipt.id, path=name)
                chunk = ctx.add(m.Chunk, document_id=document.id, version_id=version.id, ordinal=1, text=literal,
                                anchor="Texto", extractor="UTF-8", extractor_version="1")
                ctx.add(m.Evidence, item_id=item.id, request_id=request.id, document_id=document.id, chunk_id=chunk.id,
                        state="confirmada", reviewer_id=chief.id, justification="Correspondencia sintética vinculada al numeral.")
                citations = [{"document_id": document.id, "chunk_id": chunk.id}]
            ctx.add(m.Assessment, item_id=item.id, number=1, coverage=coverage, author_id=chief.id,
                    citations=citations, missing="Queda pendiente el anexo del periodo anterior." if coverage == "parcial" else "")
    memo = other.add(m.Correspondence, direction="emitida", kind="Memorando", number="MEM-DEMO-002",
                     issued=baseline, entity=secondary.entity, subject="Coordinación inicial de la auditoría sintética")
    papers.assign(other, memo, 1)


if __name__ == "__main__":
    bootstrap()
