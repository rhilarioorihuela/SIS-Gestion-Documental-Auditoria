"""Qué está vigente en la auditoría y qué impide anular una comunicación.

Al anular un oficio o carta, el registro se conserva (con su motivo y su ficha, donde siguen sus puntos y su PDF),
pero todo lo que depende de él sale de la operación: requerimiento, puntos, plazos, archivos del repositorio,
buscador, matriz y tablero. Todas las pantallas usan estas funciones para no tener que recordar cada una la regla.

Regla de anulación: un documento posterior que reitera, amplía el plazo o responde a otro lo "ancla". El documento
anclado no se puede anular mientras el posterior siga vigente; el posterior sí (y al anularlo suelta el ancla).
Una simple mención como antecedente no ancla: se quita sola al anular el documento citado.
"""
from fastapi import HTTPException
from sqlalchemy import exists, func, or_, select

from . import models as m

ANTECEDENT = "referencia"


def annulled_letters(ctx):
    return select(m.Correspondence.id).where(m.Correspondence.audit_id == ctx.audit_id, m.Correspondence.annulled)


def active_requests(ctx):
    """Requerimientos cuyo oficio sigue vigente."""
    return ctx.query(m.Request).where(m.Request.letter_id.not_in(annulled_letters(ctx)))


def active_request_ids(ctx):
    return active_requests(ctx).with_only_columns(m.Request.id)


def active_items(ctx):
    return ctx.query(m.Item).where(m.Item.request_id.in_(active_request_ids(ctx)))


def visible_document():
    """Condición sobre Document: se muestra si no pertenece a ninguna comunicación (archivo suelto o paquete)
    o si al menos uno de sus registros sigue vigente (no retirado y de una comunicación no anulada)."""
    registered = select(m.Occurrence.id).where(m.Occurrence.audit_id == m.Document.audit_id,
                                               m.Occurrence.document_id == m.Document.id)
    live = registered.where(~m.Occurrence.annulled, or_(
        m.Occurrence.letter_id.is_(None),
        ~exists(select(m.Correspondence.id).where(m.Correspondence.audit_id == m.Occurrence.audit_id,
                                                  m.Correspondence.id == m.Occurrence.letter_id,
                                                  m.Correspondence.annulled))))
    # Un archivo sin registro que pertenece a un borrador (aún en revisión o descartado) no se muestra.
    in_draft = select(m.LetterDraft.id).where(
        m.LetterDraft.audit_id == m.Document.audit_id, m.LetterDraft.status != "aceptada",
        or_(m.LetterDraft.document_id == m.Document.id,
            m.LetterDraft.attachments.op("@>")(func.jsonb_build_array(func.jsonb_build_object("document_id", m.Document.id)))))
    return or_(~exists(registered) & ~exists(in_draft), exists(live))


def ensure_active(ctx, request):
    """Los requerimientos de un oficio anulado se consultan en su ficha, pero ya no se modifican."""
    letter = ctx.get(m.Correspondence, request.letter_id)
    if letter is not None and letter.annulled:
        raise HTTPException(409, f"El oficio {letter.annulled_code or letter.number or ''} está anulado: "
                                 "su requerimiento ya no admite cambios.")
    return request


def label(letter):
    return letter.paper_code or " ".join(filter(None, [letter.kind, letter.number])) or letter.id


def letter_relations(ctx, letter):
    """Relaciones con puntos (evidencias) de los archivos vigentes de una comunicación, en cualquier estado."""
    documents = select(m.Occurrence.document_id).where(m.Occurrence.audit_id == ctx.audit_id,
                                                       m.Occurrence.letter_id == letter.id, ~m.Occurrence.annulled)
    return ctx.query(m.Evidence).where(m.Evidence.document_id.in_(documents))


def relation_counts(ctx, letter):
    counts = {"confirmada": 0, "propuesta": 0, "rechazada": 0}
    for evidence in ctx.db.scalars(letter_relations(ctx, letter)):
        counts[evidence.state] = counts.get(evidence.state, 0) + 1
    return {"confirmadas": counts["confirmada"], "propuestas": counts["propuesta"], "rechazadas": counts["rechazada"]}


def annulment_blockers(ctx, letter):
    """Motivos que impiden anular la comunicación (lista vacía si se puede anular)."""
    reasons = []
    anchors = ctx.db.execute(
        select(m.Correspondence, m.CorrespondenceLink.kind)
        .join(m.CorrespondenceLink, (m.CorrespondenceLink.audit_id == m.Correspondence.audit_id)
              & (m.CorrespondenceLink.source_id == m.Correspondence.id))
        .where(m.CorrespondenceLink.audit_id == ctx.audit_id, m.CorrespondenceLink.target_id == letter.id,
               m.CorrespondenceLink.kind != ANTECEDENT, ~m.Correspondence.annulled)
        .order_by(m.Correspondence.direction, m.Correspondence.part, m.Correspondence.seq)).all()
    verbs = {"reitera": "lo reitera", "concede_ampliacion": "amplía su plazo", "solicita_ampliacion": "pide ampliar su plazo"}
    for source, kind in anchors:
        verb = verbs.get(kind, "es su respuesta" if source.direction == "recibida" else "lo cita como respuesta")
        reasons.append(f"{label(source)} {verb}")
    items = select(m.Item.id).join(m.Request, (m.Request.audit_id == m.Item.audit_id) & (m.Request.id == m.Item.request_id)) \
        .where(m.Item.audit_id == ctx.audit_id, m.Request.letter_id == letter.id)
    if letter.direction == "recibida":
        # Documento de la entidad: sus archivos sustentan puntos. Hay que quitar esas relaciones antes de anularlo.
        confirmed = relation_counts(ctx, letter)["confirmadas"]
        if confirmed:
            reasons.append(f"tiene {confirmed} relación(es) confirmada(s) de sus archivos con puntos del requerimiento "
                           "(evidencia). Quítelas con «Quitar todas las relaciones»")
        return reasons
    evidence = ctx.db.scalar(select(m.Evidence.id).where(
        m.Evidence.audit_id == ctx.audit_id, m.Evidence.state == "confirmada",
        or_(m.Evidence.item_id.in_(items), m.Evidence.document_id.in_(
            select(m.Occurrence.document_id).where(m.Occurrence.audit_id == ctx.audit_id,
                                                   m.Occurrence.letter_id == letter.id, ~m.Occurrence.annulled))),
    ).limit(1))
    if evidence:
        reasons.append("tiene evidencia confirmada en la matriz de seguimiento")
    if ctx.db.scalar(select(m.Assessment.id).where(m.Assessment.audit_id == ctx.audit_id,
                                                   m.Assessment.item_id.in_(items)).limit(1)):
        reasons.append("sus puntos tienen evaluación de cobertura en la matriz")
    return reasons
