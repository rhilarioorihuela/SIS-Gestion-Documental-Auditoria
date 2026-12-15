"""Ficha de una comunicación (C1 o C2), documentos relacionados, ampliaciones de plazo y corrección de errores.

La ficha reúne en una sola respuesta lo que la pantalla necesita: datos del documento, archivos, documentos
relacionados (reitera, amplía el plazo de, responde a, antecedente), requerimiento con sus puntos, ampliación
concedida y el historial. Las correcciones nunca cambian el código C (es automático) y registran el motivo, el
valor anterior y el nuevo en la bitácora.

Ampliación de plazo: el oficio de ampliación queda vinculado a cada oficio cuyo plazo amplía
(concede_ampliacion). Los días concedidos se cuentan en días hábiles desde el día siguiente al vencimiento
vigente de ese oficio (ver workflow.chain_extensions).
"""
from fastapi import HTTPException
from sqlalchemy import delete, func, select

from . import models as m, schemas as s, vigencia
from .workflow import (Access, audit_calendar, audits, chain_extensions, differences, letter_files, listing, log,
                       late_business_days, request_view, request_views, row, today)

CORRECTABLE = ("kind", "number", "issued", "entity", "recipient_name", "recipient_role", "unit", "reference",
               "subject", "comment", "letter_type", "letter_type_other")
RELATION_LABELS = {"reitera": "reitera", "concede_ampliacion": "amplía el plazo", "responde": "responde",
                   "referencia": "antecedente", "solicita_ampliacion": "pide ampliar el plazo",
                   "complementa": "complementa"}
# Vínculos de un documento recibido que se corrigen en «Corregir datos» (el código C2 no cambia).
INCOMING_RELATIONS = ("responde", "solicita_ampliacion", "complementa", "referencia")
# Dirección que debe tener el documento citado por un oficio emitido, según la relación.
RELATION_TARGETS = {"reitera": ("emitida",), "concede_ampliacion": ("emitida",), "responde": ("recibida",),
                    "referencia": ("emitida", "recibida")}
EDITABLE_RELATIONS = ("reitera", "responde", "referencia")  # concede_ampliacion se corrige con la ampliación
# Acciones de la bitácora que forman el historial de la ficha.
HISTORY = ("comunicacion_emitida", "oficio_emitido_aceptado", "respuesta_registrada", "comunicacion_corregida",
           "requerimiento_creado", "numeral_creado", "numeral_editado", "numeral_retirado", "cargo_registrado",
           "comunicacion_anulada", "antecedente_retirado", "ampliacion_registrada", "ampliacion_corregida", "plazo_ampliado",
           "puntos_emparejados", "ia_externa_acceso_abierto", "ia_externa_acceso_revocado", "correccion_solicitada",
           "correccion_atendida")


def summary(letter):
    return {"id": letter.id, "paper_code": letter.paper_code, "kind": letter.kind, "number": letter.number,
            "subject": letter.subject, "direction": letter.direction, "annulled": letter.annulled}


def label(letter):
    return letter.paper_code or " ".join(filter(None, [letter.kind, letter.number])) or letter.id


def related(ctx, letter_id, outgoing=True, kinds=None, include_annulled=False):
    """[(documento, relación)]: los que esta comunicación cita (outgoing) o los que la citan a ella.
    Los anulados solo se muestran en la ficha de un documento también anulado (para conservar su contexto)."""
    mine, other = ((m.CorrespondenceLink.source_id, m.CorrespondenceLink.target_id) if outgoing
                   else (m.CorrespondenceLink.target_id, m.CorrespondenceLink.source_id))
    query = (select(m.Correspondence, m.CorrespondenceLink.kind)
             .join(m.CorrespondenceLink, (m.CorrespondenceLink.audit_id == m.Correspondence.audit_id) & (other == m.Correspondence.id))
             .where(m.Correspondence.audit_id == ctx.audit_id, mine == letter_id)
             .order_by(m.Correspondence.direction, m.Correspondence.part, m.Correspondence.seq))
    if kinds:
        query = query.where(m.CorrespondenceLink.kind.in_(kinds))
    if not include_annulled:
        query = query.where(m.Correspondence.annulled.is_(False))
    return list(ctx.db.execute(query).all())


def letter_request(ctx, letter_id):
    return ctx.db.scalar(ctx.query(m.Request).where(m.Request.letter_id == letter_id).order_by(m.Request.id).limit(1))


def history(ctx, targets):
    query = (select(m.AuditLog, m.User.name).join(m.User, m.User.id == m.AuditLog.actor_id)
             .where(m.AuditLog.audit_id == ctx.audit_id, m.AuditLog.target.in_(targets), m.AuditLog.action.in_(HISTORY))
             .order_by(m.AuditLog.created.desc()).limit(200))
    return [{"id": entry.id, "action": entry.action, "created": entry.created, "actor": name, "details": entry.details}
            for entry, name in ctx.db.execute(query)]


def extension_view(ctx, letter):
    """Ampliación que concede este oficio: decisión, días y, por cada oficio ampliado, vencimiento anterior y nuevo."""
    grants = list(ctx.db.scalars(ctx.query(m.Extension).where(m.Extension.letter_id == letter.id)))
    if not grants:
        return None
    requests_ = {request.id: request for request in ctx.db.scalars(
        ctx.query(m.Request).where(m.Request.id.in_([grant.request_id for grant in grants])))}
    letters = {entry.id: entry for entry in ctx.db.scalars(ctx.query(m.Correspondence).where(
        m.Correspondence.id.in_([request.letter_id for request in requests_.values()])))}
    first = grants[0]
    targets = [{**summary(letters[requests_[grant.request_id].letter_id]), "base_due": grant.base_due,
                "granted_due": grant.granted_due} for grant in grants]
    return {"decision": first.decision, "days": first.days, "requested_days": first.requested_days,
            "effective": first.effective, "targets": sorted(targets, key=lambda entry: entry["paper_code"] or "")}


def timeliness(ctx, letter):
    """Documento de la entidad: si llegó dentro del plazo de cada oficio al que responde (constancia de lo tardío)."""
    if letter.direction != "recibida":
        return []
    received = ctx.db.scalar(select(func.min(m.Receipt.received)).where(
        m.Receipt.audit_id == ctx.audit_id, m.Receipt.letter_id == letter.id))
    targets = [target for target, kind in related(ctx, letter.id, kinds=("responde",))]
    requests = list(ctx.db.scalars(ctx.query(m.Request).where(m.Request.letter_id.in_([target.id for target in targets]))))
    views = {view["letter_id"]: view for view in request_views(ctx, requests)}
    holidays, _ = audit_calendar(ctx)
    result = []
    for target in targets:
        view = views.get(target.id)
        if view is None:
            continue
        result.append({**summary(target), "due": view["due"], "received": received,
                       "late_days": late_business_days(view["due"], received, holidays)})
    return result


@audits.get("/correspondence/{letter_id}")
def letter_sheet(letter_id: str, ctx: Access):
    letter = ctx.get(m.Correspondence, letter_id)
    request = letter_request(ctx, letter.id)
    view = request_view(ctx, request, with_items=True) if request else None
    targets = [letter.id, *([request.id, *(item["id"] for item in view["items"])] if request else [])]
    return {**row(letter),
            "files": letter_files(ctx, [letter.id]).get(letter.id, []),
            "receipts": listing(ctx, m.Receipt, m.Receipt.letter_id == letter.id, order=m.Receipt.received),
            "related": [{**summary(entry), "relation": kind}
                        for entry, kind in related(ctx, letter.id, include_annulled=letter.annulled)],
            "related_by": [{**summary(entry), "relation": kind}
                           for entry, kind in related(ctx, letter.id, outgoing=False, include_annulled=letter.annulled)],
            "extension": extension_view(ctx, letter),
            "requested_days": asked_days(ctx, letter) if letter.direction == "recibida" else None,
            "request": view,
            "timeliness": timeliness(ctx, letter),
            "history": history(ctx, targets)}


# --- Documentos relacionados ------------------------------------------------------------------------
def checked_related(ctx, letter, links):
    """Valida los documentos relacionados de un oficio emitido; devuelve [(documento, relación)]."""
    result = []
    for link in links:
        target = ctx.get(m.Correspondence, str(link.letter_id))
        if target.id == letter.id:
            raise HTTPException(422, "Un documento no puede relacionarse consigo mismo.")
        if target.annulled:
            raise HTTPException(422, f"{label(target)} está anulado: no se puede relacionar.")
        if target.direction not in RELATION_TARGETS[link.kind]:
            raise HTTPException(422, {"reitera": "Solo se reiteran oficios emitidos por la comisión.",
                                      "concede_ampliacion": "Solo se amplía el plazo de oficios emitidos por la comisión.",
                                      "responde": "Un oficio emitido responde a documentos recibidos de la entidad (C2).",
                                      }.get(link.kind, "Relación no válida."))
        result.append((target, link.kind))
    return result


def related_labels(pairs):
    return sorted(f"{label(target)} ({RELATION_LABELS.get(kind, kind)})" for target, kind in pairs)


def replace_related(ctx, letter, pairs, kinds):
    """Deja solo las relaciones indicadas (de los tipos dados); devuelve las etiquetas antes y después."""
    before = related(ctx, letter.id, kinds=kinds)
    wanted = {(target.id, kind) for target, kind in pairs}
    for link in ctx.db.scalars(ctx.query(m.CorrespondenceLink).where(
            m.CorrespondenceLink.source_id == letter.id, m.CorrespondenceLink.kind.in_(kinds))):
        if (link.target_id, link.kind) not in wanted:
            ctx.db.delete(link)
    existing = {(target.id, kind) for target, kind in before}
    for target, kind in pairs:
        if (target.id, kind) not in existing:
            ctx.add(m.CorrespondenceLink, source_id=letter.id, target_id=target.id, kind=kind)
    return related_labels(before), related_labels(pairs)


# --- Ampliaciones de plazo ------------------------------------------------------------------------------
def extension_requests(ctx, pairs):
    """Requerimiento de cada oficio cuyo plazo se amplía; exige que tenga plazo registrado."""
    result = []
    for target, kind in pairs:
        if kind != "concede_ampliacion":
            continue
        request = letter_request(ctx, target.id)
        if request is None:
            raise HTTPException(422, f"{label(target)} no registra un pedido de información con plazo: no hay plazo que ampliar.")
        result.append((target, request))
    return result


def grant_extension(ctx, letter, pairs, grant):
    """Registra la ampliación en cada oficio ampliado y recalcula su vencimiento."""
    holidays, _ = audit_calendar(ctx)
    effective = grant.effective or letter.issued or today()
    reference = " ".join(filter(None, [letter.kind, letter.number])) or letter.paper_code or "Oficio de ampliación"
    for target, request in extension_requests(ctx, pairs):
        ctx.add(m.Extension, request_id=request.id, letter_id=letter.id, reference=reference[:150], decision=grant.decision,
                effective=effective, days=grant.days, requested_days=grant.requested_days)
        ctx.db.flush()
        chain_extensions(ctx, request, holidays)
        new_due = ctx.db.scalar(select(m.Extension.granted_due).where(
            m.Extension.audit_id == ctx.audit_id, m.Extension.request_id == request.id, m.Extension.letter_id == letter.id))
        log(ctx, "plazo_ampliado", request.id, by=letter.paper_code, decision=grant.decision, days=grant.days,
            granted_due=new_due.isoformat() if new_due else None)


def clear_extension(ctx, letter):
    """Quita la ampliación que concede este oficio (al corregirla o al anular el oficio) y recalcula los plazos."""
    request_ids = list(ctx.db.scalars(select(m.Extension.request_id).where(
        m.Extension.audit_id == ctx.audit_id, m.Extension.letter_id == letter.id)))
    ctx.db.execute(delete(m.Extension).where(m.Extension.audit_id == ctx.audit_id, m.Extension.letter_id == letter.id))
    if request_ids:
        holidays, _ = audit_calendar(ctx)
        for request in ctx.db.scalars(ctx.query(m.Request).where(m.Request.id.in_(request_ids))):
            chain_extensions(ctx, request, holidays)


def extension_summary(view):
    if view is None:
        return {}
    return {"decision": view["decision"], "days": view["days"], "requested_days": view["requested_days"],
            "effective": view["effective"], "targets": sorted(entry["paper_code"] or entry["id"] for entry in view["targets"])}


@audits.put("/correspondence/{letter_id}/extension")
def register_extension(letter_id: str, data: s.ExtensionRegistration, ctx: Access):
    """Registra o corrige la ampliación de un oficio de ampliación ya registrado."""
    letter = ctx.db.scalar(ctx.query(m.Correspondence).where(m.Correspondence.id == letter_id).with_for_update())
    if letter is None:
        raise HTTPException(404, "El registro no está disponible en esta auditoría.")
    if letter.annulled or letter.direction != "emitida" or letter.letter_type != "ampliacion":
        raise HTTPException(422, "Solo un oficio emitido vigente de tipo «Ampliación de plazo» concede ampliaciones.")
    before = extension_summary(extension_view(ctx, letter))
    if before and not data.reason:
        raise HTTPException(422, "Indique el motivo de la corrección.")
    pairs = checked_related(ctx, letter, [s.RelatedLink(letter_id=value, kind="concede_ampliacion")
                                          for value in dict.fromkeys(data.targets)])
    clear_extension(ctx, letter)
    replace_related(ctx, letter, pairs, ("concede_ampliacion",))
    grant_extension(ctx, letter, pairs, data)
    after = extension_summary(extension_view(ctx, letter))
    if before:
        changes = differences(before, after)
        if not changes:
            raise HTTPException(422, "No hay cambios que guardar.")
        log(ctx, "ampliacion_corregida", letter.id, reason=data.reason, changes=changes)
    else:
        log(ctx, "ampliacion_registrada", letter.id, reason=data.reason, targets=after["targets"], days=data.days,
            decision=data.decision)
    return letter_sheet(letter.id, ctx)


# --- Corrección de datos ---------------------------------------------------------------------------------
def check_correction(ctx, letter, data, request):
    if letter.annulled:
        raise HTTPException(422, "La comunicación está anulada: no admite correcciones.")
    if request and not data.number:
        raise HTTPException(422, "Indique el número del documento: los pedidos de información se controlan por número.")
    notification = request and ctx.db.scalar(ctx.query(m.Notification).where(m.Notification.request_id == request.id))
    if notification and data.issued and notification.effective < data.issued:
        raise HTTPException(422, "La fecha del documento es posterior a su notificación. Revise ambas fechas.")
    grants = ctx.db.scalar(ctx.query(m.Extension).where(m.Extension.letter_id == letter.id).limit(1))
    if letter.direction == "emitida" and grants is not None and data.letter_type != "ampliacion":
        raise HTTPException(422, "Este oficio concede una ampliación de plazo: no puede cambiar su tipo de oficio.")


def asked_extensions(ctx, letter):
    """Pedidos de ampliación que hizo la entidad con este documento recibido (uno por requerimiento)."""
    return list(ctx.db.scalars(ctx.query(m.Extension).where(m.Extension.letter_id == letter.id,
                                                            m.Extension.decision == "solicitada")))


def asked_days(ctx, letter):
    return next((entry.requested_days for entry in asked_extensions(ctx, letter) if entry.requested_days), None)


def answered_request_ids(ctx, letter):
    """Requerimientos cuyos puntos se relacionan con los anexos: los de los oficios que el documento responde."""
    targets = select(m.CorrespondenceLink.target_id).where(
        m.CorrespondenceLink.audit_id == ctx.audit_id, m.CorrespondenceLink.source_id == letter.id,
        m.CorrespondenceLink.kind == "responde")
    return set(ctx.db.scalars(ctx.query(m.Request).with_only_columns(m.Request.id).where(m.Request.letter_id.in_(targets))))


def correct_incoming_links(ctx, letter, data):
    """Corrige a qué oficios responde un documento recibido, de cuáles pide ampliar el plazo, a qué complementa y sus
    antecedentes. Devuelve los cambios para el historial. El código C2 no cambia (es inmodificable)."""
    from .respuestas import checked_links  # importación diferida: respuestas depende de este módulo
    from .workflow import stale

    pairs = checked_links(ctx, letter, data.links)
    if any(target.id == letter.id for target, _ in pairs):
        raise HTTPException(422, "Un documento no puede relacionarse consigo mismo.")
    changes = {}
    before_requests = answered_request_ids(ctx, letter)
    before, after = replace_related(ctx, letter, pairs, INCOMING_RELATIONS)
    if before != after:
        changes["related"] = {"antes": before, "ahora": after}
    ctx.db.flush()
    lost = before_requests - answered_request_ids(ctx, letter)
    if lost:  # los anexos ya no responden a esos pedidos: sus relaciones con puntos dejan de tener sentido
        evidence = list(ctx.db.scalars(vigencia.letter_relations(ctx, letter).where(m.Evidence.request_id.in_(lost))))
        if any(entry.state == "confirmada" for entry in evidence):
            raise HTTPException(409, "Los anexos tienen relaciones confirmadas con puntos del oficio que quita. Quítelas "
                                     "primero en «Anexos y puntos» → «Quitar todas las relaciones» y vuelva a corregir.")
        for entry in evidence:
            ctx.db.delete(entry)
    # Pedido de ampliación: se crea, se quita o se corrige en su lugar (sin rehacerlo, para no reabrir uno ya respondido).
    asked = {}
    for target, kind in pairs:
        if kind == "solicita_ampliacion":
            for request in ctx.db.scalars(ctx.query(m.Request).where(m.Request.letter_id == target.id)):
                asked[request.id] = target
    if data.requested_days and not asked:
        raise HTTPException(422, "Los días solicitados solo se indican si el documento pide ampliar el plazo de un oficio.")
    old_days = asked_days(ctx, letter)
    existing = {entry.request_id: entry for entry in asked_extensions(ctx, letter)}
    received = ctx.db.scalar(ctx.query(m.Receipt).with_only_columns(m.Receipt.received).where(
        m.Receipt.letter_id == letter.id).order_by(m.Receipt.received.desc().nulls_last()).limit(1))
    reference = " ".join(filter(None, [letter.kind, letter.number])) or letter.paper_code
    touched = set(lost)
    for request_id, entry in existing.items():
        if request_id not in asked:
            ctx.db.delete(entry)
            touched.add(request_id)
        elif entry.requested_days != data.requested_days:
            entry.requested_days = data.requested_days
    for request_id in asked.keys() - existing.keys():
        ctx.add(m.Extension, request_id=request_id, letter_id=letter.id, reference=reference[:150], decision="solicitada",
                effective=received or letter.issued, requested_days=data.requested_days)
        touched.add(request_id)
    if old_days != (data.requested_days if asked else None):
        changes["requested_days"] = {"antes": old_days, "ahora": data.requested_days if asked else None}
    for request_id in touched | (answered_request_ids(ctx, letter) - before_requests):
        stale(ctx, request_id)  # la cobertura de sus puntos debe revisarse
    return changes


@audits.put("/correspondence/{letter_id}")
def correct_letter(letter_id: str, data: s.LetterCorrection, ctx: Access):
    ctx.require_corrector()
    letter = ctx.db.scalar(ctx.query(m.Correspondence).where(m.Correspondence.id == letter_id).with_for_update())
    if letter is None:
        raise HTTPException(404, "El registro no está disponible en esta auditoría.")
    request = letter_request(ctx, letter.id)
    emitted = letter.direction == "emitida"
    check_correction(ctx, letter, data, request)
    values = data.model_dump(include=set(CORRECTABLE))
    if not emitted:
        values.pop("letter_type")  # solo los oficios emitidos tienen tipo de oficio
        values.pop("letter_type_other")
    changes = differences({key: getattr(letter, key) for key in values}, values)
    if data.related is not None and emitted:
        before, after = replace_related(ctx, letter, checked_related(ctx, letter, data.related), EDITABLE_RELATIONS)
        if before != after:
            changes["related"] = {"antes": before, "ahora": after}
    if data.links is not None and not emitted:
        changes.update(correct_incoming_links(ctx, letter, data))
    if not changes:
        raise HTTPException(422, "No hay cambios que guardar.")
    for key, value in values.items():
        setattr(letter, key, value)
    log(ctx, "comunicacion_corregida", letter.id, code=letter.paper_code, reason=data.reason, changes=changes)
    return letter_sheet(letter.id, ctx)
