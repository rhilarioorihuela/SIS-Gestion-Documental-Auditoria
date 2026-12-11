"""Ficha de una comunicación (C1 o C2) y corrección de sus errores materiales.

La ficha reúne en una sola respuesta lo que la pantalla necesita: datos del documento, archivos, oficios que reitera
o que lo reiteran, requerimiento con sus puntos y el historial de correcciones. Las correcciones nunca cambian el
código C (es automático) y siempre registran el motivo, el valor anterior y el nuevo en la bitácora.
"""
from fastapi import HTTPException
from sqlalchemy import select

from . import models as m, schemas as s
from .workflow import Access, audits, differences, letter_files, listing, log, request_view, row

CORRECTABLE = ("kind", "number", "issued", "entity", "recipient_name", "recipient_role", "unit", "reference",
               "subject", "comment", "letter_type")
# Acciones de la bitácora que forman el historial de la ficha.
HISTORY = ("comunicacion_emitida", "oficio_emitido_aceptado", "respuesta_registrada", "comunicacion_corregida",
           "requerimiento_creado", "numeral_creado", "numeral_editado", "numeral_retirado", "cargo_registrado",
           "comunicacion_anulada")


def summary(letter):
    return {"id": letter.id, "paper_code": letter.paper_code, "kind": letter.kind, "number": letter.number,
            "subject": letter.subject, "direction": letter.direction, "annulled": letter.annulled}


def linked(ctx, letter_id, kind, outgoing):
    """Comunicaciones enlazadas: las que esta reitera (outgoing) o las que la reiteran."""
    mine, other = ((m.CorrespondenceLink.source_id, m.CorrespondenceLink.target_id) if outgoing
                   else (m.CorrespondenceLink.target_id, m.CorrespondenceLink.source_id))
    ids = ctx.query(m.CorrespondenceLink).where(mine == letter_id, m.CorrespondenceLink.kind == kind).with_only_columns(other)
    query = ctx.query(m.Correspondence).where(m.Correspondence.id.in_(ids)).order_by(m.Correspondence.paper_code)
    return list(ctx.db.scalars(query))


def letter_request(ctx, letter_id):
    return ctx.db.scalar(ctx.query(m.Request).where(m.Request.letter_id == letter_id).order_by(m.Request.id).limit(1))


def history(ctx, targets):
    query = (select(m.AuditLog, m.User.name).join(m.User, m.User.id == m.AuditLog.actor_id)
             .where(m.AuditLog.audit_id == ctx.audit_id, m.AuditLog.target.in_(targets), m.AuditLog.action.in_(HISTORY))
             .order_by(m.AuditLog.created.desc()).limit(200))
    return [{"id": entry.id, "action": entry.action, "created": entry.created, "actor": name, "details": entry.details}
            for entry, name in ctx.db.execute(query)]


@audits.get("/correspondence/{letter_id}")
def letter_sheet(letter_id: str, ctx: Access):
    letter = ctx.get(m.Correspondence, letter_id)
    request = letter_request(ctx, letter.id)
    view = request_view(ctx, request, with_items=True) if request else None
    targets = [letter.id, *([request.id, *(item["id"] for item in view["items"])] if request else [])]
    return {**row(letter),
            "files": letter_files(ctx, [letter.id]).get(letter.id, []),
            "receipts": listing(ctx, m.Receipt, m.Receipt.letter_id == letter.id, order=m.Receipt.received),
            "reiterates": [summary(entry) for entry in linked(ctx, letter.id, "reitera", outgoing=True)],
            "reiterated_by": [summary(entry) for entry in linked(ctx, letter.id, "reitera", outgoing=False)],
            "responds_to": [summary(entry) for entry in linked(ctx, letter.id, "responde", outgoing=True)],
            "responses": [summary(entry) for entry in linked(ctx, letter.id, "responde", outgoing=False)],
            "request": view,
            "history": history(ctx, targets)}


def check_correction(ctx, letter, data, request):
    if letter.annulled:
        raise HTTPException(422, "La comunicación está anulada: no admite correcciones.")
    if request and not data.number:
        raise HTTPException(422, "Indique el número del documento: los pedidos de información se controlan por número.")
    notification = request and ctx.db.scalar(ctx.query(m.Notification).where(m.Notification.request_id == request.id))
    if notification and data.issued and notification.effective < data.issued:
        raise HTTPException(422, "La fecha del documento es posterior a su notificación. Revise ambas fechas.")


def replace_reiterated(ctx, letter, wanted):
    """Actualiza los oficios que reitera; devuelve los códigos antes y después para la bitácora."""
    current = linked(ctx, letter.id, "reitera", outgoing=True)
    targets = [ctx.get(m.Correspondence, str(value)) for value in dict.fromkeys(wanted)]
    if any(target.id == letter.id for target in targets):
        raise HTTPException(422, "Un oficio no puede reiterarse a sí mismo.")
    if any(target.direction != "emitida" or target.annulled for target in targets):
        raise HTTPException(422, "Solo se reiteran oficios emitidos vigentes.")
    keep = {target.id for target in targets}
    for link in ctx.db.scalars(ctx.query(m.CorrespondenceLink).where(
            m.CorrespondenceLink.source_id == letter.id, m.CorrespondenceLink.kind == "reitera")):
        if link.target_id not in keep:
            ctx.db.delete(link)
    for target in targets:
        if target.id not in {entry.id for entry in current}:
            ctx.add(m.CorrespondenceLink, source_id=letter.id, target_id=target.id, kind="reitera")
    codes = lambda entries: sorted(entry.paper_code or entry.number or entry.id for entry in entries)  # noqa: E731
    return codes(current), codes(targets)


@audits.put("/correspondence/{letter_id}")
def correct_letter(letter_id: str, data: s.LetterCorrection, ctx: Access):
    letter = ctx.db.scalar(ctx.query(m.Correspondence).where(m.Correspondence.id == letter_id).with_for_update())
    if letter is None:
        raise HTTPException(404, "El registro no está disponible en esta auditoría.")
    request = letter_request(ctx, letter.id)
    check_correction(ctx, letter, data, request)
    values = data.model_dump(include=set(CORRECTABLE))
    if letter.direction != "emitida":
        values.pop("letter_type")  # solo los oficios emitidos tienen tipo de oficio
    changes = differences({key: getattr(letter, key) for key in values}, values)
    if data.reiterates is not None and letter.direction == "emitida":
        before, after = replace_reiterated(ctx, letter, data.reiterates)
        if before != after:
            changes["reiterates"] = {"antes": before, "ahora": after}
    if not changes:
        raise HTTPException(422, "No hay cambios que guardar.")
    for key, value in values.items():
        setattr(letter, key, value)
    log(ctx, "comunicacion_corregida", letter.id, code=letter.paper_code, reason=data.reason, changes=changes)
    return letter_sheet(letter.id, ctx)
