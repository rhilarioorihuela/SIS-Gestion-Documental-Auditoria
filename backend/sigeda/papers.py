"""Códigos C de papeles de trabajo.

C1.<parte>.<n> para documentos emitidos y C2.<parte>.<n> para recibidos. El archivo principal (el oficio o la
carta misma) lleva el mismo código de la comunicación; sus adjuntos (cargos, anexos) son <código>.<m>, desde 1.
El correlativo es automático, inmodificable y sin huecos: al anular un registro su código queda libre
y lo toma el siguiente documento que se registre en la misma dirección y parte.
"""

import re

from fastapi import HTTPException
from sqlalchemy import select, text

from . import models as m

PREFIX = {"emitida": "C1", "recibida": "C2"}
CODE = re.compile(r"^C([12])\.(\d+)(?:\.(\d+))?$")


def letter_code(direction, part, seq):
    return f"{PREFIX[direction]}.{part}.{seq}"


def parse(code, direction):
    """Código histórico → (parte, correlativo). C1.n del Excel equivale a C1.1.n."""
    match = CODE.match((code or "").strip().replace(" ", ""))
    if not match or match.group(1) != PREFIX[direction][1]:
        return None
    if match.group(3) is None:
        return 1, int(match.group(2))
    part = int(match.group(2))
    return (part, int(match.group(3))) if part in (1, 2) else None


def lock(ctx, *key):
    ctx.db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": ":".join(map(str, (ctx.audit_id, *key)))})


def smallest_free(used):
    seq = 1
    while seq in used:
        seq += 1
    return seq


def current_part(ctx):
    return m.stage_part(ctx.db.get(m.Audit, ctx.audit_id).stage)


def part_for(ctx, direction, targets=()):
    """Emitidos: parte de la etapa actual. Recibidos: la parte del oficio que responden, si lo hay."""
    if direction == "recibida" and targets:
        parts = [part for part in ctx.db.scalars(select(m.Correspondence.part).where(
            m.Correspondence.audit_id == ctx.audit_id, m.Correspondence.id.in_(list(targets)))) if part]
        if parts:
            return min(parts)
    return current_part(ctx)


def assign(ctx, letter, part=None, wanted=None):
    """Asigna el código C. `wanted` respeta un correlativo histórico si está libre."""
    if letter.seq:
        return letter.paper_code
    part = part or part_for(ctx, letter.direction)
    lock(ctx, "letter", letter.direction, part)
    used = set(ctx.db.scalars(select(m.Correspondence.seq).where(
        m.Correspondence.audit_id == ctx.audit_id, m.Correspondence.direction == letter.direction, m.Correspondence.part == part,
        m.Correspondence.seq.is_not(None), m.Correspondence.id != letter.id)))
    seq = wanted if wanted and wanted not in used else smallest_free(used)
    letter.part, letter.seq, letter.paper_code = part, seq, letter_code(letter.direction, part, seq)
    ctx.db.flush()
    return letter.paper_code


MAIN = 0  # correlativo interno del archivo principal: su código es el de la comunicación


def assign_attachment(ctx, occurrence, main=False):
    """Código del archivo cargado en una comunicación.

    Principal (`main`): el mismo código de la comunicación (C1.1.1). Adjunto: <código>.<m> con m desde 1 (C1.1.1.1).
    """
    if occurrence.seq is not None or not occurrence.letter_id or occurrence.package_id:
        return occurrence.paper_code
    letter = ctx.get(m.Correspondence, occurrence.letter_id)
    if not letter.paper_code:
        return None
    lock(ctx, "file", letter.id)
    used = set(ctx.db.scalars(select(m.Occurrence.seq).where(
        m.Occurrence.audit_id == ctx.audit_id, m.Occurrence.letter_id == letter.id, m.Occurrence.seq.is_not(None), m.Occurrence.id != occurrence.id)))
    if main:
        if MAIN in used:
            raise HTTPException(409, f"{letter.paper_code} ya tiene su documento principal. Retírelo primero o cargue este archivo como adjunto.")
        occurrence.seq, occurrence.paper_code = MAIN, letter.paper_code
    else:
        occurrence.seq = smallest_free(used)
        occurrence.paper_code = f"{letter.paper_code}.{occurrence.seq}"
    ctx.db.flush()
    return occurrence.paper_code


def annul_letter(ctx, letter, reason):
    if letter.annulled:
        raise HTTPException(409, "La comunicación ya está anulada.")
    letter.annulled, letter.annulled_code, letter.annulled_reason = True, letter.paper_code, reason
    letter.annulled_at, letter.annulled_by = m.now(), ctx.user_id
    letter.seq = letter.paper_code = None
    for occurrence in ctx.db.scalars(ctx.query(m.Occurrence).where(m.Occurrence.letter_id == letter.id)):
        occurrence.seq = occurrence.paper_code = None
    ctx.db.flush()


def annul_attachment(ctx, occurrence):
    if occurrence.annulled:
        raise HTTPException(409, "El archivo ya fue retirado.")
    occurrence.annulled, occurrence.seq, occurrence.paper_code = True, None, None
    ctx.db.flush()


def code_sort_key(code):
    return tuple(int(piece) for piece in re.findall(r"\d+", code or "")) or (999999,)

