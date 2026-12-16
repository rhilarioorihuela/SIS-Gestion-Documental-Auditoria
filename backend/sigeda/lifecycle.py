"""Ciclo de la auditoría de desempeño: idea, comisión, código ADE, etapas y entregables."""

from datetime import date
from typing import Annotated

from fastapi import Depends, HTTPException
from pydantic import Field
from sqlalchemy import delete, select, text

from . import models as m, schemas as s, tablero
from .security import CHIEF_ROLES, Account, Scope, account, managed, session, set_scope, viewer
from .workflow import Access, api, audits, log, row

Person = Annotated[Account, Depends(account)]
Manager = Annotated[Scope, Depends(managed)]
Viewer = Annotated[Scope, Depends(viewer)]


# --- Comisión ----------------------------------------------------------------------------------
def commission_roles(data: s.Commission):
    roles = [(str(data.supervisor_id), "supervisor"), (str(data.chief_id), "jefe")]
    roles += [(str(member), "integrante") for member in data.member_ids]
    people = [person for person, _ in roles]
    if len(set(people)) != len(people):
        raise HTTPException(422, "Una persona no puede ocupar dos posiciones en la misma comisión.")
    return roles


def validate_people(db, roles):
    ids = [person for person, _ in roles]
    found = {user.id: user for user in db.scalars(select(m.User).where(m.User.id.in_(ids)))}
    for person, role in roles:
        user = found.get(person)
        if user is None or not user.active:
            raise HTTPException(422, "Alguna persona seleccionada no existe o su cuenta está inactiva.")
        if not user.cgr_code or not user.career:
            raise HTTPException(422, f"Complete el código CGR y la carrera de {user.name} antes de incluirla en la comisión.")


def snapshot(ctx, part, roles):
    ctx.db.execute(delete(m.CommissionHistory).where(
        m.CommissionHistory.audit_id == ctx.audit_id, m.CommissionHistory.part == part))
    for person, role in roles:
        ctx.add(m.CommissionHistory, part=part, user_id=person, role=role, recorded_by=ctx.user_id)


def apply_commission(ctx, roles):
    current = {member.user_id: member for member in ctx.db.scalars(ctx.query(m.Member))}
    wanted = dict(roles)
    for person, member in current.items():
        if person not in wanted:
            ctx.db.delete(member)
        elif member.role != wanted[person]:
            member.role = wanted[person]
    ctx.db.flush()
    for person, role in roles:
        if person not in current:
            ctx.add(m.Member, user_id=person, role=role)


def commission_view(ctx, part=None):
    query = (select(m.CommissionHistory, m.User.name, m.User.cgr_code)
             .join(m.User, m.User.id == m.CommissionHistory.user_id)
             .where(m.CommissionHistory.audit_id == ctx.audit_id))
    if part:
        query = query.where(m.CommissionHistory.part == part)
    order = {role: index for index, role in enumerate(m.ROLES)}
    records = [{"part": entry.part, "user_id": entry.user_id, "role": entry.role, "name": name, "cgr_code": code}
               for entry, name, code in ctx.db.execute(query)]
    return sorted(records, key=lambda entry: (entry["part"], order[entry["role"]], entry["name"]))


def next_code(db, year):
    last = db.execute(text("""
        INSERT INTO audit_counters (year, last) VALUES (:year, 1)
        ON CONFLICT (year) DO UPDATE SET last = audit_counters.last + 1 RETURNING last
    """), {"year": year}).scalar_one()
    return f"ADE-{year}-{last}"


# --- Auditorías --------------------------------------------------------------------------------
def audit_view(audit, role, is_admin=False):
    # can_correct: jefatura, supervisión o administración corrigen lo registrado; los integrantes lo solicitan.
    return {**row(audit), "role": role, "stage_label": m.STAGE_LABELS.get(audit.stage, audit.stage),
            "part": m.stage_part(audit.stage), "can_correct": role in CHIEF_ROLES or is_admin}


@api.get("/audits")
def list_audits(person: Person, db=Depends(session)):
    set_scope(db, "user_id", person.id)
    if person.is_admin:
        set_scope(db, "is_admin", "true")
    member = select(m.Member.audit_id, m.Member.role).where(m.Member.user_id == person.id).subquery()
    query = select(m.Audit, member.c.role).outerjoin(member, member.c.audit_id == m.Audit.id)
    if not person.is_admin:
        query = query.where(member.c.role.is_not(None))
    # La administración trabaja en todas las auditorías (decisión del usuario, 15/12/2026), aunque no integre la comisión.
    return [audit_view(audit, role or ("admin" if person.is_admin else None), person.is_admin)
            for audit, role in db.execute(query.order_by(m.Audit.created.desc()))]


@api.post("/audits", status_code=201)
def create_audit(data: s.AuditInput, person: Person, db=Depends(session)):
    roles = commission_roles(data.commission)
    if not person.is_admin and str(data.commission.chief_id) != person.id:
        raise HTTPException(403, "Solo la administración o el propio jefe de comisión registran una auditoría.")
    validate_people(db, roles)
    audit_id = m.identity()
    set_scope(db, "user_id", person.id)
    set_scope(db, "audit_id", audit_id)
    audit = m.Audit(id=audit_id, code=next_code(db, date.today().year), name=data.name, entity=data.entity,
                    period=data.period, stage="por_iniciar", created_by=person.id)
    db.add(audit)
    db.flush()
    ctx = Scope(db, audit_id, person.id, "admin" if person.is_admin else "jefe")
    for user_id, role in roles:
        ctx.add(m.Member, user_id=user_id, role=role)
    snapshot(ctx, 1, roles)
    ctx.add(m.Settings)
    log(ctx, "auditoria_creada", audit_id, code=audit.code)
    return audit_view(audit, "jefe" if str(data.commission.chief_id) == person.id else ("admin" if person.is_admin else None),
                      person.is_admin)


@audits.get("/overview")
def overview(ctx: Viewer):
    audit = ctx.db.get(m.Audit, ctx.audit_id)
    milestones = {milestone.stage: row(milestone) for milestone in ctx.db.scalars(ctx.query(m.Milestone))}
    stages = [{"id": stage, "label": m.STAGE_LABELS[stage], "part": m.stage_part(stage),
               "deliverable": m.DELIVERABLES.get(stage), "milestone": milestones.get(stage),
               "status": "completada" if m.STAGES.index(stage) < m.STAGES.index(audit.stage)
               else "en_curso" if stage == audit.stage else "pendiente"} for stage in m.STAGES]
    view = {"audit": audit_view(audit, ctx.role, ctx.is_admin), "stages": stages, "commission": commission_view(ctx)}
    if ctx.role != "admin":
        view["summary"] = correspondence_summary(ctx)
    return view


def chain_answers(ctx, answers):
    """Una respuesta a un reiterativo vale también para el oficio que reitera, y al revés: toda la cadena comparte
    el mejor estado de respuesta (completa sobre parcial)."""
    links = ctx.db.execute(select(m.CorrespondenceLink.source_id, m.CorrespondenceLink.target_id).where(
        m.CorrespondenceLink.audit_id == ctx.audit_id, m.CorrespondenceLink.kind == "reitera",
        m.CorrespondenceLink.source_id.not_in(select(m.Correspondence.id).where(
            m.Correspondence.audit_id == ctx.audit_id, m.Correspondence.annulled)))).all()
    group = {}

    def find(node):
        while group.get(node, node) != node:
            node = group[node]
        return node
    for source, target in links:
        group[find(source)] = find(target)
    best = {}
    for letter, state in answers.items():
        root = find(letter)
        best[root] = "completa" if state == "completa" or best.get(root) == "completa" else "parcial"
    nodes = set(answers) | {node for link in links for node in link}
    return {node: best[find(node)] for node in nodes if find(node) in best}


def correspondence_summary(ctx):
    """Estado de la correspondencia para la supervisión: totales por parte y requerimientos por atender."""
    from sqlalchemy import func

    from .workflow import request_views

    totals = {part: {"emitida": 0, "recibida": 0, "anulada": 0} for part in (1, 2)}
    for direction, part, annulled, count in ctx.db.execute(
        select(m.Correspondence.direction, m.Correspondence.part, m.Correspondence.annulled, func.count())
        .where(m.Correspondence.audit_id == ctx.audit_id).group_by(m.Correspondence.direction, m.Correspondence.part,
                                                                    m.Correspondence.annulled)):
        bucket = totals[part or 1]
        bucket["anulada" if annulled else direction] += count
    requests_ = request_views(ctx, ctx.db.scalars(
        ctx.query(m.Request).join(m.Correspondence, (m.Correspondence.audit_id == m.Request.audit_id)
                                  & (m.Correspondence.id == m.Request.letter_id))
        .where(m.Correspondence.annulled.is_(False))))
    letters = [request["letter_id"] for request in requests_]
    answers = {}
    for target, completeness in ctx.db.execute(
        select(m.CorrespondenceLink.target_id, m.Receipt.completeness)
        .join(m.Correspondence, (m.Correspondence.audit_id == m.CorrespondenceLink.audit_id)
              & (m.Correspondence.id == m.CorrespondenceLink.source_id))
        .outerjoin(m.Receipt, (m.Receipt.audit_id == m.Correspondence.audit_id) & (m.Receipt.letter_id == m.Correspondence.id))
        .where(m.CorrespondenceLink.audit_id == ctx.audit_id, m.CorrespondenceLink.target_id.in_(letters),
               m.Correspondence.direction == "recibida",  # solo lo que envía la entidad cuenta como respuesta
               m.CorrespondenceLink.kind.not_in(("solicita_ampliacion", "referencia")),  # pedir plazo no es responder
               m.Correspondence.annulled.is_(False))):
        answers[target] = "completa" if completeness == "completa" or answers.get(target) == "completa" else "parcial"
    answers = chain_answers(ctx, answers)
    pending = []
    for request in requests_:
        response = answers.get(request["letter_id"], "sin_respuesta")
        letter = request["letter"] or {}
        pending.append({"id": request["id"], "paper_code": letter.get("paper_code"), "number": letter.get("number"),
                        "subject": letter.get("subject"), "part": letter.get("part"), "due": request["due"],
                        "deadline": request["deadline"], "response": response,
                        "extension_pending": request["extension_pending"],
                        "overdue": request["deadline"] == "vencido" and response != "completa"})
    pending.sort(key=lambda entry: (not entry["extension_pending"], entry["response"] == "completa", not entry["overdue"],
                                    entry["paper_code"] or ""))
    counts = {state: sum(entry["response"] == state for entry in pending) for state in ("sin_respuesta", "parcial", "completa")}
    return {"parts": totals, "requests": pending, "request_counts": {
        **counts, "vencidos": sum(e["overdue"] for e in pending),
        "ampliaciones_por_responder": sum(bool(e["extension_pending"]) for e in pending)}}


@audits.put("")
def edit_audit(data: s.AuditEdit, ctx: Manager):
    audit = ctx.db.get(m.Audit, ctx.audit_id)
    values = data.model_dump()
    if values["os_part2"] and m.stage_part(audit.stage) == 1:
        raise HTTPException(422, "La orden de servicio de la Parte 2 se registra desde la etapa de Planificación.")
    for key, value in values.items():
        setattr(audit, key, value)
    log(ctx, "auditoria_editada", ctx.audit_id)
    return audit_view(audit, ctx.role, ctx.is_admin)


@audits.put("/commission")
def replace_commission(data: s.Commission, ctx: Manager):
    roles = commission_roles(data)
    validate_people(ctx.db, roles)
    audit = ctx.db.get(m.Audit, ctx.audit_id)
    if audit.stage == "concluida":
        raise HTTPException(422, "La auditoría está concluida: su comisión ya no se modifica.")
    apply_commission(ctx, roles)
    snapshot(ctx, m.stage_part(audit.stage), roles)
    log(ctx, "comision_actualizada", ctx.audit_id, part=m.stage_part(audit.stage))
    return commission_view(ctx)


# --- Etapas ------------------------------------------------------------------------------------
class StageClose(s.Input):
    number: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    approved_on: date
    document_id: str | None = Field(default=None, max_length=36)
    notified_on: date | None = None
    notification_document_id: str | None = Field(default=None, max_length=36)
    notes: str = Field(default="", max_length=3000)
    commission: s.Commission | None = None  # Al pasar a la Parte 2: comisión confirmada o modificada.


class MilestoneEdit(s.Input):
    number: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    notified_on: date | None = None
    notification_document_id: str | None = Field(default=None, max_length=36)
    notes: str = Field(default="", max_length=3000)


def check_document(ctx, document_id):
    if document_id:
        ctx.get(m.Document, document_id)


@audits.post("/stage/start")
def start_planning(ctx: Access):
    ctx.require_chief()
    audit = ctx.db.scalar(select(m.Audit).where(m.Audit.id == ctx.audit_id).with_for_update())
    if audit.stage != "por_iniciar":
        raise HTTPException(409, "La auditoría ya inició el Planeamiento.")
    audit.stage = "planeamiento"
    log(ctx, "etapa_iniciada", ctx.audit_id, stage="planeamiento")
    return overview(ctx)


@audits.post("/stage/close")
def close_stage(data: StageClose, ctx: Access):
    ctx.require_chief()
    audit = ctx.db.scalar(select(m.Audit).where(m.Audit.id == ctx.audit_id).with_for_update())
    stage = audit.stage
    if stage not in m.DELIVERABLES:
        raise HTTPException(409, "La etapa actual no se cierra con un entregable.")
    tablero.check_closing(ctx, stage)
    if data.number is None and stage != "ejecucion":
        raise HTTPException(422, f"Indique el número del {m.DELIVERABLES[stage]}.")
    if data.notified_on and data.notified_on < data.approved_on:
        raise HTTPException(422, "La notificación no puede ser anterior a la aprobación.")
    check_document(ctx, data.document_id)
    check_document(ctx, data.notification_document_id)
    following = m.STAGES[m.STAGES.index(stage) + 1]
    if m.stage_part(following) == 2 and m.stage_part(stage) == 1:
        if data.commission is None:
            raise HTTPException(422, "Confirme o modifique la comisión que continúa en la Parte 2.")
        roles = commission_roles(data.commission)
        validate_people(ctx.db, roles)
        apply_commission(ctx, roles)
        snapshot(ctx, 2, roles)
    ctx.add(m.Milestone, stage=stage, deliverable=m.DELIVERABLES[stage], number=data.number,
            approved_on=data.approved_on, document_id=data.document_id, notified_on=data.notified_on,
            notification_document_id=data.notification_document_id, notes=data.notes, created_by=ctx.user_id)
    audit.stage = following
    log(ctx, "etapa_cerrada", ctx.audit_id, stage=stage, following=following)
    if ctx.db.scalar(select(m.Member.id).where(m.Member.audit_id == ctx.audit_id, m.Member.user_id == ctx.user_id)) is None:
        # Quien cerró la etapa dejó la comisión de la Parte 2: la respuesta se limita al resultado.
        return {"stage": following}
    return overview(ctx)


@audits.put("/milestones/{stage}")
def edit_milestone(stage: str, data: MilestoneEdit, ctx: Access):
    ctx.require_chief()
    milestone = ctx.db.scalar(ctx.query(m.Milestone).where(m.Milestone.stage == stage))
    if milestone is None:
        raise HTTPException(404, "Esa etapa aún no tiene entregable registrado.")
    if data.notified_on and data.notified_on < milestone.approved_on:
        raise HTTPException(422, "La notificación no puede ser anterior a la aprobación.")
    check_document(ctx, data.notification_document_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(milestone, key, value)
    log(ctx, "entregable_actualizado", milestone.id, stage=stage)
    return row(milestone)
