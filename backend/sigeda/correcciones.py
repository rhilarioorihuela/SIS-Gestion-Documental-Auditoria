"""Solicitudes de corrección (decisión del usuario, 15/12/2026).

Los integrantes registran y, si advierten un error en lo registrado, lo solicitan aquí; solo jefatura, supervisión o
administración corrigen. La solicitud queda pendiente hasta que alguno de ellos la atiende con una nota de lo hecho.
Ambos pasos quedan en el historial de la ficha del documento.
"""

from typing import Annotated

from fastapi import HTTPException
from pydantic import Field, StringConstraints
from sqlalchemy import select

from . import models as m
from .letters import summary
from .schemas import Input
from .workflow import Access, audits, log, row

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=4000)]


class CorrectionAsk(Input):
    text: Text


class CorrectionDone(Input):
    resolution: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = Field(default="")


def view(ctx, entry, letters=None):
    names = dict(ctx.db.execute(select(m.User.id, m.User.name).where(
        m.User.id.in_([value for value in (entry.requested_by, entry.resolved_by) if value]))).all())
    letter = (letters or {}).get(entry.letter_id) or ctx.get(m.Correspondence, entry.letter_id)
    return {**row(entry), "requester": names.get(entry.requested_by, ""), "resolver": names.get(entry.resolved_by or "", ""),
            "letter": summary(letter)}


@audits.post("/correspondence/{letter_id}/correction-requests", status_code=201)
def ask_correction(letter_id: str, data: CorrectionAsk, ctx: Access):
    """Cualquier miembro de la comisión describe lo que está mal en un documento registrado."""
    letter = ctx.get(m.Correspondence, letter_id)
    if letter.annulled:
        raise HTTPException(422, "El documento está anulado: no admite correcciones.")
    entry = ctx.add(m.CorrectionRequest, letter_id=letter.id, requested_by=ctx.user_id, text=data.text)
    log(ctx, "correccion_solicitada", letter.id, code=letter.paper_code, request=entry.id, texto=data.text)
    return view(ctx, entry)


@audits.get("/correction-requests")
def list_corrections(ctx: Access, status: str | None = "pendiente", letter_id: str | None = None):
    query = ctx.query(m.CorrectionRequest).order_by(m.CorrectionRequest.created.desc()).limit(200)
    if status:
        query = query.where(m.CorrectionRequest.status == status)
    if letter_id:
        query = query.where(m.CorrectionRequest.letter_id == letter_id)
    entries = list(ctx.db.scalars(query))
    letters = {letter.id: letter for letter in ctx.db.scalars(ctx.query(m.Correspondence).where(
        m.Correspondence.id.in_([entry.letter_id for entry in entries])))}
    return [view(ctx, entry, letters) for entry in entries]


@audits.post("/correction-requests/{request_id}/resolve")
def resolve_correction(request_id: str, data: CorrectionDone, ctx: Access):
    """Jefatura, supervisión o administración marcan la solicitud como atendida (corrigieron o no correspondía)."""
    ctx.require_corrector()
    entry = ctx.get(m.CorrectionRequest, request_id)
    if entry.status == "atendida":
        raise HTTPException(409, "La solicitud ya fue atendida.")
    entry.status, entry.resolved_by, entry.resolved, entry.resolution = "atendida", ctx.user_id, m.now(), data.resolution
    letter = ctx.get(m.Correspondence, entry.letter_id)
    log(ctx, "correccion_atendida", letter.id, code=letter.paper_code, request=entry.id, nota=data.resolution)
    return view(ctx, entry)
