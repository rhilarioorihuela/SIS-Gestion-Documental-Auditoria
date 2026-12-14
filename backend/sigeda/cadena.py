"""Cadena de un pedido: el oficio original y sus reiterativos, leídos como un solo pedido por punto.

Reglas acordadas con la comisión (14/12/2026):
- Un reiterativo solo repite puntos del oficio original (a veces precisando el detalle). Nunca pide información nueva:
  para eso se emite otro oficio. Por eso cada punto del reiterativo apunta al punto que reitera (`reiterates_item_id`).
- A veces conserva la numeración y a veces renumera («1. En el punto 22 no se consideró…»). El sistema (o la IA, al leer
  el oficio) propone el emparejamiento y el auditor lo confirma o lo corrige; la corrección exige motivo y queda en la
  bitácora.
- Lo que la entidad envía en respuesta a cualquier oficio de la cadena vale para el punto: las relaciones de los
  archivos con un punto de un reiterativo cuentan para el punto original.
- El estado «completo» de un punto no se deduce de las relaciones (varios documentos parciales pueden completarlo):
  aquí solo se resume lo recibido; la evaluación del punto es un paso posterior del auditor.
"""
import re

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from . import models as m, schemas as s, vigencia
from .workflow import Access, audit_calendar, audits, late_business_days, log, request_views, stale

REITERATES = "reitera"
# «punto 22», «punto N.° 22», «numeral 3.1», «literal b)», «ítem 4»
MENTION = re.compile(r"\b(?:punto|numeral|literal|[ií]tem)s?\s*(?:n\s*[.°º]*\s*)?[\"«(]?([0-9]+(?:\.[0-9]+)*|[a-z])\b", re.I)


class PairInput(s.Input):
    item_id: str
    reiterates_item_id: str | None = None


class PairingInput(s.Input):
    pairs: list[PairInput] = Field(max_length=200)
    reason: str = Field(default="", max_length=1000)


# --- Propuesta de emparejamiento ---------------------------------------------------------------------
def propose(numeral, text, candidates, hint=None):
    """Punto reiterado más probable: el que indique la IA, el que mencione el texto («en el punto 22») o el de
    igual numeral. `candidates` son los puntos del oficio reiterado: [{"id", "numeral"}]. Devuelve el id o None."""
    by_numeral = {}
    for candidate in candidates:
        by_numeral.setdefault(str(candidate["numeral"]).strip().lower().rstrip(".)"), candidate["id"])
    for value in (hint, *(found.group(1) for found in MENTION.finditer(text or ""))):
        key = str(value or "").strip().lower().rstrip(".)")
        if key and key in by_numeral:
            return by_numeral[key]
    return by_numeral.get(str(numeral or "").strip().lower().rstrip(".)"))


# --- Consultas ---------------------------------------------------------------------------------------
def reiterated_letters(ctx, letter_id):
    """Oficios vigentes que este documento reitera."""
    return list(ctx.db.scalars(
        select(m.Correspondence).join(m.CorrespondenceLink, (m.CorrespondenceLink.audit_id == m.Correspondence.audit_id)
                                      & (m.CorrespondenceLink.target_id == m.Correspondence.id))
        .where(m.CorrespondenceLink.audit_id == ctx.audit_id, m.CorrespondenceLink.source_id == letter_id,
               m.CorrespondenceLink.kind == REITERATES, ~m.Correspondence.annulled)
        .order_by(m.Correspondence.part, m.Correspondence.seq)))


def reiterating_letters(ctx, letter_id):
    """Oficios vigentes que reiteran a este."""
    return list(ctx.db.scalars(
        select(m.Correspondence).join(m.CorrespondenceLink, (m.CorrespondenceLink.audit_id == m.Correspondence.audit_id)
                                      & (m.CorrespondenceLink.source_id == m.Correspondence.id))
        .where(m.CorrespondenceLink.audit_id == ctx.audit_id, m.CorrespondenceLink.target_id == letter_id,
               m.CorrespondenceLink.kind == REITERATES, ~m.Correspondence.annulled)
        .order_by(m.Correspondence.part, m.Correspondence.seq)))


def letter_items(ctx, letter_ids):
    """Puntos de los requerimientos de esos oficios, en orden: [(oficio, item)]."""
    if not letter_ids:
        return []
    rows = ctx.db.execute(
        select(m.Correspondence, m.Item)
        .join(m.Request, (m.Request.audit_id == m.Correspondence.audit_id) & (m.Request.letter_id == m.Correspondence.id))
        .join(m.Item, (m.Item.audit_id == m.Request.audit_id) & (m.Item.request_id == m.Request.id))
        .where(m.Correspondence.audit_id == ctx.audit_id, m.Correspondence.id.in_(letter_ids))
        .order_by(m.Correspondence.part, m.Correspondence.seq, m.Item.position)).all()
    return [(letter, item) for letter, item in rows]


def point(letter, item):
    return {"id": item.id, "letter_id": letter.id, "paper_code": letter.paper_code, "number": letter.number,
            "numeral": item.numeral, "summary": item.description or (item.text or "")[:60], "text": item.text}


def candidate_items(ctx, letter_id):
    """Puntos que este oficio puede reiterar: los de los oficios que cita como «reitera»."""
    return [point(letter, item) for letter, item in letter_items(ctx, [letter.id for letter in reiterated_letters(ctx, letter_id)])]


class DraftPoint(s.Input):
    numeral: str = Field(default="", max_length=40)
    text: str = Field(default="", max_length=20000)
    reiterates: str | None = Field(default=None, max_length=40)


class ProposalInput(s.Input):
    """Oficio en revisión (aún sin registrar): los oficios que reitera y sus puntos."""
    letter_ids: list[str] = Field(max_length=20)
    points: list[DraftPoint] = Field(max_length=200)


@audits.post("/pairing-proposal")
def pairing_proposal(data: ProposalInput, ctx: Access):
    """Para la revisión de un oficio nuevo: puntos de los oficios que reitera y el emparejamiento propuesto."""
    letters = [ctx.get(m.Correspondence, letter_id) for letter_id in data.letter_ids]
    candidates = [point(letter, item) for letter, item in letter_items(ctx, [entry.id for entry in letters if not entry.annulled])]
    return {"candidates": candidates,
            "proposals": [propose(entry.numeral, entry.text, candidates, entry.reiterates) for entry in data.points]}


# --- Emparejamiento de un reiterativo ----------------------------------------------------------------
@audits.get("/correspondence/{letter_id}/pairing")
def pairing(letter_id: str, ctx: Access):
    """Puntos del reiterativo con el punto que reiteran (guardado) y una propuesta para los que no lo tienen."""
    letter = ctx.get(m.Correspondence, letter_id)
    candidates = candidate_items(ctx, letter.id)
    own = [point(letter, item) | {"reiterates_item_id": item.reiterates_item_id}
           for letter, item in letter_items(ctx, [letter.id])]
    for entry in own:
        entry["proposed_item_id"] = None if entry["reiterates_item_id"] else propose(entry["numeral"], entry["text"], candidates)
    return {"letter": {"id": letter.id, "paper_code": letter.paper_code, "number": letter.number},
            "reiterated": [{"id": entry.id, "paper_code": entry.paper_code, "number": entry.number}
                           for entry in reiterated_letters(ctx, letter.id)],
            "points": own, "candidates": candidates}


def check_pair(ctx, item, target_id, allowed):
    if target_id is None:
        return None
    if target_id not in allowed:
        raise HTTPException(422, "El punto elegido no pertenece a un oficio que este documento reitera.")
    if target_id == item.id:
        raise HTTPException(422, "Un punto no puede reiterarse a sí mismo.")
    return target_id


@audits.put("/correspondence/{letter_id}/pairing")
def save_pairing(letter_id: str, data: PairingInput, ctx: Access):
    """Guarda qué punto del oficio reiterado repite cada punto. Cambiar un emparejamiento ya guardado exige motivo."""
    letter = ctx.get(m.Correspondence, letter_id)
    if letter.annulled:
        raise HTTPException(409, "El documento está anulado: no admite cambios.")
    allowed = {entry["id"]: entry for entry in candidate_items(ctx, letter.id)}
    items = {item.id: item for _, item in letter_items(ctx, [letter.id])}
    changes = []
    for pair in data.pairs:
        item = items.get(pair.item_id)
        if item is None:
            raise HTTPException(422, "Hay puntos que no pertenecen a este documento.")
        target = check_pair(ctx, item, pair.reiterates_item_id, allowed)
        if target != item.reiterates_item_id:
            changes.append((item, target))
    if any(item.reiterates_item_id for item, _ in changes) and len(data.reason.strip()) < 5:
        raise HTTPException(422, "Indique el motivo de la corrección (mínimo 5 caracteres): cambia un emparejamiento ya guardado.")
    described = []
    for item, target in changes:
        before = item.reiterates_item_id
        item.reiterates_item_id = target
        stale(ctx, item.request_id, item.id)
        described.append({"punto": item.numeral,
                          "antes": f"{allowed[before]['paper_code']} punto {allowed[before]['numeral']}" if before in allowed else None,
                          "ahora": f"{allowed[target]['paper_code']} punto {allowed[target]['numeral']}" if target else None})
    if described:
        log(ctx, "puntos_emparejados", letter.id, code=letter.paper_code, reason=data.reason.strip() or None, changes=described)
    return pairing(letter_id, ctx)


# --- Cadena y estado por punto ----------------------------------------------------------------------
def chain_letters(ctx, letter):
    """Oficio original (raíz) y todos sus reiterativos vigentes, en orden de registro."""
    root, seen = letter, {letter.id}
    while True:
        parents = [entry for entry in reiterated_letters(ctx, root.id) if entry.id not in seen]
        if not parents:
            break
        root = parents[0]
        seen.add(root.id)
    ordered, queue, seen = [], [root], {root.id}
    while queue:
        current = queue.pop(0)
        ordered.append(current)
        for child in reiterating_letters(ctx, current.id):
            if child.id not in seen:
                seen.add(child.id)
                queue.append(child)
    return ordered


def evidence_rows(ctx, item_ids):
    """Relaciones vigentes (no rechazadas) de archivos con esos puntos, con el código del archivo y del documento."""
    if not item_ids:
        return []
    rows = ctx.db.execute(
        select(m.Evidence, m.Occurrence.paper_code, m.Correspondence.paper_code, m.Correspondence.id, m.Document.name,
               m.Receipt.received)
        .join(m.Document, (m.Document.audit_id == m.Evidence.audit_id) & (m.Document.id == m.Evidence.document_id))
        .join(m.Occurrence, (m.Occurrence.audit_id == m.Evidence.audit_id) & (m.Occurrence.document_id == m.Evidence.document_id))
        .join(m.Correspondence, (m.Correspondence.audit_id == m.Occurrence.audit_id) & (m.Correspondence.id == m.Occurrence.letter_id))
        .outerjoin(m.Receipt, (m.Receipt.audit_id == m.Occurrence.audit_id) & (m.Receipt.id == m.Occurrence.receipt_id))
        .where(m.Evidence.audit_id == ctx.audit_id, m.Evidence.item_id.in_(item_ids), m.Evidence.state != "rechazada",
               ~m.Occurrence.annulled, ~m.Correspondence.annulled, m.Correspondence.direction == "recibida")
        .order_by(m.Correspondence.part, m.Correspondence.seq, m.Occurrence.seq)).all()
    seen, result = set(), []
    for evidence, file_code, letter_code, letter_id, name, received in rows:
        if evidence.id in seen:
            continue
        seen.add(evidence.id)
        result.append({"item_id": evidence.item_id, "file_code": file_code, "letter_code": letter_code,
                       "letter_id": letter_id, "name": name, "relation_type": evidence.relation_type,
                       "state": evidence.state, "document_id": evidence.document_id, "received": received})
    return result


def preliminary(entries):
    """Resumen de lo recibido (no es la evaluación de completitud, que hace el auditor)."""
    if not entries:
        return "sin_documentos"
    if all(entry["state"] == "propuesta" for entry in entries):
        return "propuestas_sin_confirmar"
    return "con_documentos"


@audits.get("/correspondence/{letter_id}/chain")
def chain(letter_id: str, ctx: Access):
    letter = ctx.get(m.Correspondence, letter_id)
    letters = chain_letters(ctx, letter)
    requests = list(ctx.db.scalars(ctx.query(m.Request).where(m.Request.letter_id.in_([entry.id for entry in letters]))))
    views = {view["letter_id"]: view for view in request_views(ctx, requests)}
    pairs = letter_items(ctx, [entry.id for entry in letters])
    items = {item.id: (owner, item) for owner, item in pairs}

    def root_of(item):
        seen = {item.id}
        while item.reiterates_item_id and item.reiterates_item_id in items and item.reiterates_item_id not in seen:
            seen.add(item.reiterates_item_id)
            item = items[item.reiterates_item_id][1]
        return item

    root = letters[0]
    groups = {}
    unpaired = []
    for owner, item in pairs:
        base = root_of(item)
        if owner.id != root.id and base.id == item.id:  # punto de un reiterativo aún sin emparejar
            unpaired.append(point(owner, item))
            continue
        groups.setdefault(base.id, []).append((owner, item))
    evidence = evidence_rows(ctx, list(items))
    by_item = {}
    for entry in evidence:
        by_item.setdefault(entry["item_id"], []).append(entry)
    order = {entry.id: position for position, entry in enumerate(letters)}
    holidays, _ = audit_calendar(ctx)
    points = []
    for base_id, members in groups.items():
        owner, base = items[base_id]
        members.sort(key=lambda pair: order[pair[0].id])
        received = [entry for _, member in members for entry in by_item.get(member.id, [])]
        last = members[-1][0]  # el plazo que rige es el del último oficio de la cadena que pide el punto
        view = views.get(last.id) or {}
        for entry in received:  # constancia de lo que llegó después del plazo que rige
            entry["late_days"] = late_business_days(view.get("due"), entry["received"], holidays)
        points.append({
            **point(owner, base),
            "requested_in": [{"letter_id": who.id, "paper_code": who.paper_code, "numeral": member.numeral,
                              "item_id": member.id, "text": member.text if member.id != base.id else None}
                             for who, member in members],
            "received": received,
            "counts": {kind: sum(entry["relation_type"] == kind for entry in received)
                       for kind in ("DIRECTA", "PARCIAL", "COMPLEMENTARIA", "REFERENCIAL")},
            "status": preliminary(received),
            "due": view.get("due"), "deadline": view.get("deadline"), "due_letter": last.paper_code,
            "extension_pending": view.get("extension_pending"),
        })
    return {"letters": [{"id": entry.id, "paper_code": entry.paper_code, "number": entry.number, "issued": entry.issued,
                         "root": entry.id == root.id, "due": (views.get(entry.id) or {}).get("due"),
                         "deadline": (views.get(entry.id) or {}).get("deadline"),
                         "points": sum(1 for owner, _ in pairs if owner.id == entry.id)} for entry in letters],
            "points": points, "unpaired": unpaired}


def reiterated_by(ctx, item_id):
    """Puntos vigentes que reiteran a este (impiden quitarlo)."""
    return list(ctx.db.scalars(ctx.query(m.Item).where(m.Item.reiterates_item_id == item_id,
                                                       m.Item.request_id.in_(vigencia.active_request_ids(ctx)))))
