from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import hashlib
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update

from . import models as m, papers, schemas as s, vigencia
from .security import Account, Scope, account, authorized, current_user

api = APIRouter(prefix="/api/v1")
audits = APIRouter(prefix="/api/v1/audits/{audit_id}")
Access = Annotated[Scope, Depends(authorized)]
UserId = Annotated[str, Depends(current_user)]
Person = Annotated[Account, Depends(account)]


def row(record, exclude=()):
    if record is None:
        return None
    return {column.key: getattr(record, column.key) for column in record.__table__.columns if column.key not in exclude}


def listing(ctx, model, *filters, order=None):
    query = ctx.query(model).where(*filters)
    return [row(record) for record in ctx.db.scalars(query.order_by(order) if order is not None else query)]


def grouped(records, key):
    result = defaultdict(list)
    for record in records:
        result[record[key]].append(record)
    return result


def settings(ctx):
    return ctx.db.scalar(ctx.query(m.Settings))


def log(ctx, action, target, **details):
    ctx.add(m.AuditLog, actor_id=ctx.user_id, action=action, target=target, details=details)


def business_due(notified, days, holidays):
    """Plazo en días hábiles contado desde el día siguiente a la notificación."""
    if notified is None:
        return None
    blocked = set(holidays)
    result = notified
    while days:
        result += timedelta(days=1)
        if result.weekday() < 5 and result.isoformat() not in blocked:
            days -= 1
    return result


def today():
    return datetime.now(ZoneInfo("America/Lima")).date()


def audit_calendar(ctx, current=None):
    """Días que no cuentan para los plazos de la auditoría y huella de ese calendario.

    Son los feriados y días no laborables nacionales, los de la región de la entidad y los días
    adicionales que la comisión registró solo para esta auditoría.
    """
    current = current or settings(ctx)
    query = select(m.Holiday.day).where(
        (m.Holiday.region.is_(None)) | (m.Holiday.region == current.region) if current.region else m.Holiday.region.is_(None))
    days = {day.isoformat() for day in ctx.db.scalars(query)} | set(current.holidays or [])
    key = hashlib.sha256("|".join([current.region or "", *sorted(days)]).encode()).hexdigest()
    return days, key


def sync_due_dates(ctx):
    """Recalcula los vencimientos notificados si cambió el calendario (feriados nuevos, región o días propios)."""
    current = settings(ctx)
    if current is None:
        return
    days, key = audit_calendar(ctx, current)
    if current.calendar_key == key:
        return
    notified = dict(ctx.db.execute(select(m.Notification.request_id, m.Notification.effective)
                                   .where(m.Notification.audit_id == ctx.audit_id)).all())
    for request in ctx.db.scalars(ctx.query(m.Request).where(m.Request.id.in_(list(notified)))):
        if request.explicit_due is None:
            request.original_due = business_due(notified[request.id], request.business_days, days)
        request.calendar_version = current.calendar_version
        chain_extensions(ctx, request, days)
    current.calendar_key = key


# --- Auditorías y membresías ------------------------------------------------------------------
@audits.get("/settings")
def get_settings(ctx: Access):
    from .config import AUTH_MODE
    from .providers import provider_status

    current = settings(ctx)
    return {**row(current, ("drive_root", "calendar_key")), "role": ctx.role, "auth_mode": AUTH_MODE,
            **provider_status(current)}


@audits.put("/settings/calendar")
def calendar(data: s.CalendarInput, ctx: Access):
    ctx.require_chief()
    current = ctx.db.scalar(ctx.query(m.Settings).with_for_update())
    values = sorted({holiday.isoformat() for holiday in data.holidays})
    if current.holidays != values or current.region != data.region:
        current.holidays = values
        current.region = data.region
        current.calendar_version += 1
    sync_due_dates(ctx)
    log(ctx, "calendario_actualizado", current.id, version=current.calendar_version, region=current.region)
    return row(current, ("drive_root", "calendar_key"))


@audits.get("/members")
def members(ctx: Access):
    """Comisión vigente. Los datos personales solo se muestran a jefatura y supervisión."""
    private = ctx.role in ("jefe", "supervisor")
    order = {role: index for index, role in enumerate(m.ROLES)}
    query = select(m.Member, m.User).join(m.User, m.User.id == m.Member.user_id).where(m.Member.audit_id == ctx.audit_id)
    records = [{**row(member), "name": user.name, "email": user.email, "active": user.active, "cgr_code": user.cgr_code,
                "career": user.career, **({"birth_date": user.birth_date, "phone": user.phone} if private else {})}
               for member, user in ctx.db.execute(query)]
    return sorted(records, key=lambda entry: (order.get(entry["role"], 9), entry["name"]))


@audits.get("/activity")
def activity(ctx: Access, limit: int = 100):
    query = (select(m.AuditLog, m.User.name).join(m.User, m.User.id == m.AuditLog.actor_id)
             .where(m.AuditLog.audit_id == ctx.audit_id).order_by(m.AuditLog.created.desc())
             .limit(max(1, min(limit, 500))))
    return [{**row(record), "actor": name} for record, name in ctx.db.execute(query)]


# --- Correspondencia ---------------------------------------------------------------------------
@audits.get("/correspondence")
def correspondence(ctx: Access, direction: str | None = None, limit: int | None = None, annulled: bool = False,
                   order: str = "fecha"):
    filters = [m.Correspondence.direction == direction] if direction else []
    filters.append(m.Correspondence.annulled.is_(annulled))
    sort = ((m.Correspondence.direction, m.Correspondence.part, m.Correspondence.seq) if order == "codigo"
            else (m.Correspondence.issued.desc().nulls_last(), m.Correspondence.part.desc(), m.Correspondence.seq.desc()))
    query = ctx.query(m.Correspondence).where(*filters).order_by(*sort)
    if limit:
        query = query.limit(max(1, min(limit, 5000)))
    letters = [row(record) for record in ctx.db.scalars(query)]
    ids = [letter["id"] for letter in letters]
    receipts = grouped(listing(ctx, m.Receipt, m.Receipt.letter_id.in_(ids),
                               order=m.Receipt.received.desc().nulls_last()), "letter_id")
    links = grouped(listing(ctx, m.CorrespondenceLink, m.CorrespondenceLink.source_id.in_(ids)), "source_id")
    files = letter_files(ctx, ids)
    for letter in letters:
        letter["receipts"] = receipts.get(letter["id"], [])
        letter["links"] = links.get(letter["id"], [])
        letter["files"] = files.get(letter["id"], [])
    return letters


def letter_files(ctx, letter_ids):
    """Archivos vigentes de cada comunicación, en orden de código: el principal (seq 0) y luego .1, .2…"""
    files = listing(ctx, m.Occurrence, m.Occurrence.letter_id.in_(letter_ids), m.Occurrence.package_id.is_(None),
                    m.Occurrence.annulled.is_(False), order=m.Occurrence.seq)
    names = dict(ctx.db.execute(select(m.Document.id, m.Document.name).where(
        m.Document.audit_id == ctx.audit_id, m.Document.id.in_({f["document_id"] for f in files}))).all())
    return grouped([{"id": f["id"], "letter_id": f["letter_id"], "document_id": f["document_id"],
                     "paper_code": f["paper_code"], "main": f["seq"] == papers.MAIN,
                     "name": names.get(f["document_id"], f["path"])} for f in files], "letter_id")


@audits.post("/correspondence/{letter_id}/annul")
def annul_letter(letter_id: str, data: s.AnnulInput, ctx: Access):
    from .letters import clear_extension  # importación diferida: letters depende de este módulo

    letter = ctx.get(m.Correspondence, letter_id)
    if letter.annulled:
        raise HTTPException(409, "La comunicación ya está anulada.")
    blockers = vigencia.annulment_blockers(ctx, letter)
    if blockers:
        raise HTTPException(409, f"No se puede anular {vigencia.label(letter)} porque " + "; ".join(blockers)
                            + ". Resuelva primero lo indicado.")
    code = letter.paper_code
    leftovers = list(ctx.db.scalars(vigencia.letter_relations(ctx, letter)))  # solo quedan propuestas o rechazadas
    for evidence in leftovers:
        ctx.db.delete(evidence)
    release_antecedents(ctx, letter, code)
    clear_extension(ctx, letter)  # un oficio de ampliación anulado deja de ampliar plazos
    papers.annul_letter(ctx, letter, data.reason)
    log(ctx, "comunicacion_anulada", letter.id, code=code, reason=data.reason, relaciones_sin_confirmar=len(leftovers))
    return row(letter)


@audits.get("/correspondence/{letter_id}/annul-check")
def annul_check(letter_id: str, ctx: Access):
    """Lo que la pantalla de anulación muestra antes de anular: impedimentos y relaciones de sus archivos con puntos."""
    letter = ctx.get(m.Correspondence, letter_id)
    return {"blockers": vigencia.annulment_blockers(ctx, letter), "relations": vigencia.relation_counts(ctx, letter)}


def release_antecedents(ctx, letter, code):
    """Quien solo lo citaba como antecedente pierde ese vínculo; queda anotado en su historial."""
    links = list(ctx.db.scalars(ctx.query(m.CorrespondenceLink).where(
        m.CorrespondenceLink.target_id == letter.id, m.CorrespondenceLink.kind == vigencia.ANTECEDENT)))
    for link in links:
        log(ctx, "antecedente_retirado", link.source_id, code=code, reason=f"Se anuló el documento citado ({code})")
        ctx.db.delete(link)
    ctx.db.flush()


@audits.post("/occurrences/{occurrence_id}/annul")
def annul_file(occurrence_id: str, ctx: Access):
    occurrence = ctx.get(m.Occurrence, occurrence_id)
    code = occurrence.paper_code
    papers.annul_attachment(ctx, occurrence)
    log(ctx, "archivo_retirado", occurrence.id, code=code)
    return row(occurrence)


@audits.post("/correspondence", status_code=201)
def create_letter(data: s.LetterInput, ctx: Access):
    letter = ctx.add(m.Correspondence, direction="emitida", created_by=ctx.user_id, **data.model_dump())
    papers.assign(ctx, letter)
    log(ctx, "comunicacion_emitida", letter.id, code=letter.paper_code)
    return row(letter)


@audits.post("/responses", status_code=201)
def create_response(data: s.ResponseInput, ctx: Access):
    requirements = [vigencia.ensure_active(ctx, ctx.get(m.Request, str(value))) for value in dict.fromkeys(data.request_ids)]
    letter_ids = {request.letter_id for request in requirements}
    letter = ctx.add(m.Correspondence, direction="recibida", created_by=ctx.user_id, **data.letter.model_dump())
    papers.assign(ctx, letter, papers.part_for(ctx, "recibida", letter_ids))
    receipt = ctx.add(m.Receipt, letter_id=letter.id, **data.receipt.model_dump())
    for letter_id in letter_ids:
        ctx.add(m.CorrespondenceLink, source_id=letter.id, target_id=letter_id)
    for request in ctx.db.scalars(ctx.query(m.Request).where(m.Request.letter_id.in_(letter_ids))):
        stale(ctx, request.id)
    log(ctx, "respuesta_registrada", letter.id)
    return {"letter": row(letter), "receipt": row(receipt)}


@audits.post("/correspondence/{letter_id}/receipts", status_code=201)
def add_receipt(letter_id: str, data: s.ReceiptInput, ctx: Access):
    letter = ctx.get(m.Correspondence, letter_id)
    if letter.direction != "recibida":
        raise HTTPException(422, "Solo se registran recepciones de comunicaciones recibidas.")
    receipt = ctx.add(m.Receipt, letter_id=letter_id, **data.model_dump())
    log(ctx, "recepcion_registrada", receipt.id)
    return row(receipt)


def stale(ctx, request_id, item_id=None):
    items = ctx.query(m.Item).where(m.Item.request_id == request_id).with_only_columns(m.Item.id)
    if item_id:
        items = items.where(m.Item.id == item_id)
    ctx.db.execute(update(m.Assessment).where(
        m.Assessment.audit_id == ctx.audit_id, m.Assessment.item_id.in_(items),
        ~m.Assessment.stale,
    ).values(stale=True))


# --- Requerimientos y plazos -------------------------------------------------------------------
def deadline(request, extensions, date_now):
    grants = [ext for ext in extensions if ext["decision"] in m.GRANTS and ext["granted_due"] and ext["effective"]
              and ext["effective"] <= date_now]
    active = max(grants, key=lambda ext: (ext["effective"], ext["created"])) if grants else None
    due = active["granted_due"] if active else request["original_due"]
    state = "sin_notificar" if due is None else "vencido" if due < date_now else "vigente"
    if due is not None and pending_extension(extensions):
        state = "ampliacion_pedida"  # la entidad pidió ampliación y la comisión aún no responde: no se muestra vencido
    return due, state


DECIDED = ("concedida", "parcial", "denegada")


def pending_extension(extensions):
    """Último pedido de ampliación de la entidad que la comisión aún no responde (concede, concede en parte o deniega)."""
    asked = [ext for ext in extensions if ext["decision"] == "solicitada"]
    if not asked:
        return None
    last = max(asked, key=lambda ext: ext["created"])
    answered = any(ext["decision"] in DECIDED and ext["created"] >= last["created"] for ext in extensions)
    return None if answered else last


def late_business_days(due, received, holidays):
    """Días hábiles transcurridos después del vencimiento hasta la recepción (0 si llegó a tiempo o falta un dato)."""
    if due is None or received is None or received <= due:
        return 0
    blocked, count, day = set(holidays), 0, due
    while day < received:
        day += timedelta(days=1)
        if day.weekday() < 5 and day.isoformat() not in blocked:
            count += 1
    return count


def request_views(ctx, records):
    """Vista de requerimientos cargada en bloque (sin consultas por registro)."""
    records = list(records)
    sync_due_dates(ctx)  # Actualiza en el lugar los registros ya cargados si cambió el calendario.
    requests_ = [row(record) for record in records]
    if not requests_:
        return []
    ids = [request["id"] for request in requests_]
    letters = {letter["id"]: letter for letter in listing(
        ctx, m.Correspondence, m.Correspondence.id.in_({request["letter_id"] for request in requests_}))}
    notifications = {item["request_id"]: item for item in listing(ctx, m.Notification, m.Notification.request_id.in_(ids))}
    extensions = grouped(listing(ctx, m.Extension, m.Extension.request_id.in_(ids), order=m.Extension.created),
                         "request_id")
    counts = dict(ctx.db.execute(
        select(m.Item.request_id, func.count()).where(m.Item.audit_id == ctx.audit_id, m.Item.request_id.in_(ids))
        .group_by(m.Item.request_id)
    ).all())
    date_now = today()
    for request in requests_:
        request["letter"] = letters.get(request["letter_id"])
        request["notification"] = notifications.get(request["id"])
        request["extensions"] = extensions.get(request["id"], [])
        request["due"], request["deadline"] = deadline(request, request["extensions"], date_now)
        request["extension_pending"] = pending_extension(request["extensions"])
        request["item_count"] = counts.get(request["id"], 0)
    return requests_


def request_view(ctx, request, with_items=False):
    result = request_views(ctx, [request])[0]
    if with_items:
        result["items"] = listing(ctx, m.Item, m.Item.request_id == request.id, order=m.Item.position)
        requirements = grouped(listing(ctx, m.ItemRequirement, m.ItemRequirement.item_id.in_(
            [item["id"] for item in result["items"]])), "item_id")
        for item in result["items"]:
            item["requirements"] = [entry["text"] for entry in requirements.get(item["id"], [])]
        links = listing(ctx, m.CorrespondenceLink, m.CorrespondenceLink.target_id == request.letter_id,
                        m.CorrespondenceLink.kind.not_in(("solicita_ampliacion", "referencia")))  # pedir plazo no es responder
        responses = {letter["id"]: letter for letter in listing(
            ctx, m.Correspondence, m.Correspondence.id.in_([link["source_id"] for link in links]),
            m.Correspondence.direction == "recibida", m.Correspondence.annulled.is_(False))}
        links = [link for link in links if link["source_id"] in responses]
        receipts = grouped(listing(ctx, m.Receipt, m.Receipt.letter_id.in_(list(responses))), "letter_id")
        due = result["due"]
        holidays, _ = audit_calendar(ctx)
        result["responses"] = []
        for link in links:
            response = dict(responses[link["source_id"]])
            response["link_kind"] = link["kind"]
            response["receipts"] = receipts.get(response["id"], [])
            for receipt in response["receipts"]:
                receipt["late"] = receipt["received"] > due if due and receipt["received"] else None
                receipt["late_days"] = late_business_days(due, receipt["received"], holidays)
            result["responses"].append(response)
    return result


@audits.get("/requests")
def requests(ctx: Access):
    views = request_views(ctx, ctx.db.scalars(vigencia.active_requests(ctx)))
    return sorted(views, key=lambda view: ((view["letter"] or {}).get("issued") or datetime.max.date(),
                                           view["legacy_code"] or ""))


@audits.post("/requests", status_code=201)
def create_request(data: s.RequirementInput, ctx: Access):
    if not data.letter.number:
        raise HTTPException(422, "Indique el número de oficio.")
    letter = ctx.add(m.Correspondence, direction="emitida", created_by=ctx.user_id, **data.letter.model_dump())
    papers.assign(ctx, letter)
    return register_request(ctx, letter, data)


def register_request(ctx, letter, data):
    request = ctx.add(m.Request, letter_id=letter.id, business_days=data.business_days,
                      explicit_due=data.explicit_due)
    log(ctx, "requerimiento_creado", request.id)
    return request_view(ctx, request, True)


@audits.post("/correspondence/{letter_id}/requests", status_code=201)
def request_from_letter(letter_id: str, data: s.DeadlineInput, ctx: Access):
    letter = ctx.get(m.Correspondence, letter_id)
    if letter.direction != "emitida" or not letter.number:
        raise HTTPException(422, "Seleccione un oficio emitido con número.")
    return register_request(ctx, letter, data)


@audits.get("/requests/{request_id}")
def request_detail(request_id: str, ctx: Access):
    return request_view(ctx, ctx.get(m.Request, request_id), True)


def replace_requirements(ctx, item_id, requirements):
    ctx.db.execute(delete(m.ItemRequirement).where(
        m.ItemRequirement.audit_id == ctx.audit_id, m.ItemRequirement.item_id == item_id,
    ))
    for value in requirements:
        ctx.add(m.ItemRequirement, item_id=item_id, text=value)


def validate_parent(ctx, request_id, parent_id, item_id=None):
    visited = {item_id}
    current = parent_id
    while current is not None:
        if current in visited:
            raise HTTPException(422, "La jerarquía de numerales contiene un ciclo.")
        parent = ctx.get(m.Item, current)
        if parent.request_id != request_id:
            raise HTTPException(422, "El numeral superior pertenece a otro oficio.")
        visited.add(current)
        current = parent.parent_id


@audits.post("/requests/{request_id}/items", status_code=201)
def add_item(request_id: str, data: s.ItemInput, ctx: Access):
    request = ctx.db.scalar(ctx.query(m.Request).where(m.Request.id == request_id).with_for_update())
    if request is None:
        raise HTTPException(404, "Requerimiento no disponible.")
    vigencia.ensure_active(ctx, request)
    parent_id = str(data.parent_id) if data.parent_id else None
    validate_parent(ctx, request_id, parent_id)
    position = ctx.db.scalar(select(func.max(m.Item.position)).where(
        m.Item.audit_id == ctx.audit_id, m.Item.request_id == request_id,
    )) or 0
    item = ctx.add(m.Item, request_id=request_id, numeral=data.numeral, text=data.text,
                   description=data.description or None, parent_id=parent_id, position=position + 1)
    replace_requirements(ctx, item.id, data.requirements)
    log(ctx, "numeral_creado", item.id)
    return {**row(item), "requirements": data.requirements}


@audits.put("/request-items/{item_id}")
def edit_item(item_id: str, data: s.ItemEdit, ctx: Access):
    """Corrige un numeral: guarda la versión anterior en el propio numeral y el motivo en la bitácora."""
    item = ctx.get(m.Item, item_id)
    vigencia.ensure_active(ctx, ctx.db.scalar(ctx.query(m.Request).where(m.Request.id == item.request_id).with_for_update()))
    ctx.db.refresh(item)
    parent_id = str(data.parent_id) if data.parent_id else None
    validate_parent(ctx, item.request_id, parent_id, item.id)
    previous = [r["text"] for r in listing(ctx, m.ItemRequirement, m.ItemRequirement.item_id == item.id)]
    item.revisions = [*item.revisions, {"numeral": item.numeral, "text": item.text, "description": item.description,
                                      "parent_id": item.parent_id, "requirements": previous,
                                      "at": m.now().isoformat(), "by": ctx.user_id, "reason": data.reason}]
    changes = differences({"numeral": item.numeral, "description": item.description, "text": item.text},
                          {"numeral": data.numeral, "description": data.description or None, "text": data.text})
    item.numeral, item.text, item.parent_id = data.numeral, data.text, parent_id
    item.description = data.description or None
    replace_requirements(ctx, item.id, data.requirements)
    stale(ctx, item.request_id, item.id)
    log(ctx, "numeral_editado", item.request_id, item=item.id, numeral=item.numeral, reason=data.reason, changes=changes)
    return {**row(item), "requirements": data.requirements}


def differences(before, after):
    """Campos que cambian, con su valor anterior y el nuevo, listos para la bitácora."""
    plain = lambda value: value.isoformat() if hasattr(value, "isoformat") else value  # noqa: E731
    return {key: {"antes": plain(before[key]), "ahora": plain(after[key])}
            for key in after if plain(before[key]) != plain(after[key])}


@audits.post("/request-items/{item_id}/remove")
def remove_item(item_id: str, data: s.AnnulInput, ctx: Access):
    """Quita un numeral registrado por error. Si ya tiene evidencia o evaluaciones, se corrige en lugar de quitarse."""
    item = ctx.get(m.Item, item_id)
    vigencia.ensure_active(ctx, ctx.db.scalar(ctx.query(m.Request).where(m.Request.id == item.request_id).with_for_update()))
    if ctx.db.scalar(ctx.query(m.Item).where(m.Item.parent_id == item.id).limit(1)) is not None:
        raise HTTPException(409, "Primero quite los numerales que dependen de este.")
    for table in (m.Evidence, m.Assessment):
        if ctx.db.scalar(ctx.query(table).where(table.item_id == item.id).limit(1)) is not None:
            raise HTTPException(409, "El numeral ya tiene evidencia o evaluaciones vinculadas: corríjalo con «Editar».")
    if ctx.db.scalar(ctx.query(m.Item).where(m.Item.reiterates_item_id == item.id,
                                             m.Item.request_id.in_(vigencia.active_request_ids(ctx))).limit(1)) is not None:
        raise HTTPException(409, "Un punto de un reiterativo repite este numeral: corrija primero el emparejamiento del reiterativo.")
    details = {"numeral": item.numeral, "text": item.text, "reason": data.reason}
    ctx.db.execute(delete(m.ItemRequirement).where(m.ItemRequirement.audit_id == ctx.audit_id,
                                                   m.ItemRequirement.item_id == item.id))
    ctx.db.delete(item)
    log(ctx, "numeral_retirado", item.request_id, **details)
    return {"removed": item_id}


@audits.put("/requests/{request_id}/notification")
def notify(request_id: str, data: s.NotificationInput, ctx: Access):
    request = ctx.db.scalar(ctx.query(m.Request).where(m.Request.id == request_id).with_for_update())
    if request is None:
        raise HTTPException(404, "Requerimiento no disponible.")
    vigencia.ensure_active(ctx, request)
    letter = ctx.get(m.Correspondence, request.letter_id)
    if letter.issued and data.effective < letter.issued:
        raise HTTPException(422, "La fecha de notificación es anterior a la emisión.")
    if request.explicit_due and request.explicit_due < data.effective:
        raise HTTPException(422, "El vencimiento expreso es anterior a la notificación.")
    current = ctx.db.scalar(ctx.query(m.Notification).where(m.Notification.request_id == request_id))
    values = data.model_dump(mode="json", exclude={"effective"})
    if data.document_id:
        ctx.get(m.Document, str(data.document_id))
    values["effective"] = data.effective
    if current is None:
        ctx.add(m.Notification, request_id=request_id, **values)
    else:
        if any(getattr(current, key) != value for key, value in values.items()):
            current.revisions = [*current.revisions, {
                "effective": current.effective.isoformat(),
                "channel": current.channel,
                "reference": current.reference,
                "document_id": current.document_id,
                "due": request.original_due.isoformat() if request.original_due else None,
                "calendar_version": request.calendar_version,
                "edited_at": m.now().isoformat(),
                "edited_by": ctx.user_id,
            }]
        for key, value in values.items():
            setattr(current, key, value)
    apply_due(ctx, request, data.effective)
    log(ctx, "cargo_registrado", request.id)
    return request_view(ctx, request, True)


def apply_due(ctx, request, effective):
    calendar_ = settings(ctx)
    days, _ = audit_calendar(ctx, calendar_)
    request.original_due = request.explicit_due or business_due(effective, request.business_days, days)
    request.calendar_version = calendar_.calendar_version
    chain_extensions(ctx, request, days)


def chain_extensions(ctx, request, holidays):
    """Recalcula en orden las ampliaciones concedidas por días.

    Cada una cuenta sus días hábiles desde el día siguiente al vencimiento vigente antes de ella (base_due):
    el plazo original o el que dejó la ampliación anterior. Las registradas a mano conservan su fecha.
    """
    extensions = ctx.db.scalars(ctx.query(m.Extension).where(m.Extension.request_id == request.id))
    current = request.original_due
    for extension in sorted(extensions, key=lambda ext: (ext.effective or date.max, ext.created or m.now())):
        if extension.decision not in m.GRANTS:
            continue
        if extension.days:
            extension.base_due = current
            extension.granted_due = business_due(current, extension.days, holidays)
        current = extension.granted_due or current


@audits.post("/requests/{request_id}/extensions", status_code=201)
def extend(request_id: str, data: s.ExtensionInput, ctx: Access):
    request = vigencia.ensure_active(ctx, ctx.get(m.Request, request_id))
    if data.decision in m.GRANTS:
        if not data.effective or not data.granted_due or request.original_due is None:
            raise HTTPException(422, "La concesión requiere notificación, vencimiento y plazo original.")
        if data.granted_due < max(data.effective, request.original_due):
            raise HTTPException(422, "El nuevo vencimiento es anterior al plazo original o a la concesión.")
    elif data.granted_due:
        raise HTTPException(422, "Solo una concesión registra un nuevo vencimiento.")
    extension = ctx.add(m.Extension, request_id=request_id, **data.model_dump())
    log(ctx, "ampliacion_registrada", extension.id)
    return row(extension)


# --- Evidencia y cobertura ---------------------------------------------------------------------
def evidence_view(ctx, relation):
    document = ctx.get(m.Document, relation.document_id)
    chunk = ctx.get(m.Chunk, relation.chunk_id) if relation.chunk_id else None
    return {**row(relation), "document_name": document.name, "document_code": document.code,
            "document_sha256": document.sha256, "document_status": document.status, "chunk": row(chunk)}


@audits.get("/request-items/{item_id}/evidence")
def evidence(item_id: str, ctx: Access):
    ctx.get(m.Item, item_id)
    return [evidence_view(ctx, relation) for relation in ctx.db.scalars(
        ctx.query(m.Evidence).where(m.Evidence.item_id == item_id).order_by(m.Evidence.created)
    )]


@audits.get("/requests/{request_id}/evidence")
def office_evidence(request_id: str, ctx: Access):
    ctx.get(m.Request, request_id)
    return [evidence_view(ctx, relation) for relation in ctx.db.scalars(
        ctx.query(m.Evidence).where(m.Evidence.request_id == request_id, m.Evidence.item_id.is_(None))
        .order_by(m.Evidence.created)
    )]


def create_evidence(ctx, request_id, item_id, data):
    vigencia.ensure_active(ctx, ctx.get(m.Request, request_id))
    document = ctx.get(m.Document, str(data.document_id))
    if data.chunk_id:
        chunk = ctx.get(m.Chunk, str(data.chunk_id))
        if chunk.document_id != document.id:
            raise HTTPException(422, "El fragmento pertenece a otro documento.")
    relation = ctx.add(m.Evidence, request_id=request_id, item_id=item_id, **data.model_dump(mode="json"),
                       reviewer_id=ctx.user_id if data.state != "propuesta" else None)
    stale(ctx, request_id, item_id)
    log(ctx, "evidencia_vinculada", relation.id)
    return evidence_view(ctx, relation)


@audits.post("/request-items/{item_id}/evidence", status_code=201)
def add_evidence(item_id: str, data: s.EvidenceInput, ctx: Access):
    item = ctx.get(m.Item, item_id)
    return create_evidence(ctx, item.request_id, item.id, data)


@audits.post("/requests/{request_id}/evidence", status_code=201)
def add_office_evidence(request_id: str, data: s.EvidenceInput, ctx: Access):
    request = ctx.get(m.Request, request_id)
    return create_evidence(ctx, request.id, None, data)


@audits.put("/evidence/{relation_id}")
def review_evidence(relation_id: str, data: s.EvidenceEdit, ctx: Access):
    relation = ctx.get(m.Evidence, relation_id)
    vigencia.ensure_active(ctx, ctx.get(m.Request, relation.request_id))
    if relation.state == "confirmada" and data.state != "confirmada":
        ctx.require_corrector()  # cambiar una relación ya confirmada es una corrección
    relation.state, relation.justification = data.state, data.justification
    relation.reviewer_id = ctx.user_id if data.state != "propuesta" else None
    stale(ctx, relation.request_id, relation.item_id)
    log(ctx, "evidencia_revisada", relation.id, state=data.state)
    return evidence_view(ctx, relation)


@audits.get("/request-items/{item_id}/assessments")
def assessments(item_id: str, ctx: Access):
    ctx.get(m.Item, item_id)
    return listing(ctx, m.Assessment, m.Assessment.item_id == item_id, order=m.Assessment.number.desc())


@audits.post("/request-items/{item_id}/assessments", status_code=201)
def assess(item_id: str, data: s.AssessmentInput, ctx: Access):
    item = ctx.db.scalar(ctx.query(m.Item).where(m.Item.id == item_id).with_for_update())
    if item is None:
        raise HTTPException(404, "Numeral no disponible.")
    vigencia.ensure_active(ctx, ctx.get(m.Request, item.request_id))
    confirmed = listing(ctx, m.Evidence, m.Evidence.item_id == item_id, m.Evidence.state == "confirmada")
    if data.coverage in ("completa", "parcial") and not confirmed:
        raise HTTPException(422, "Confirme al menos una relación de evidencia antes de registrar cobertura.")
    citations = [{"document_id": relation["document_id"], "chunk_id": relation["chunk_id"]}
                 for relation in confirmed]
    version = ctx.db.scalar(select(func.max(m.Assessment.number)).where(
        m.Assessment.audit_id == ctx.audit_id, m.Assessment.item_id == item_id,
    )) or 0
    record = ctx.add(m.Assessment, item_id=item_id, number=version + 1, author_id=ctx.user_id,
                     citations=citations, **data.model_dump())
    log(ctx, "cobertura_registrada", record.id, coverage=data.coverage)
    return row(record)


def latest_assessments(ctx):
    query = (ctx.query(m.Assessment).distinct(m.Assessment.item_id)
             .order_by(m.Assessment.item_id, m.Assessment.number.desc()))
    return {record.item_id: row(record) for record in ctx.db.scalars(query)}


def evidence_counts(ctx):
    counts = defaultdict(Counter)
    for item_id, state, total in ctx.db.execute(
        select(m.Evidence.item_id, m.Evidence.state, func.count()).where(
            m.Evidence.audit_id == ctx.audit_id, m.Evidence.item_id.is_not(None),
        ).group_by(m.Evidence.item_id, m.Evidence.state)
    ):
        counts[item_id][state] = total
    return counts


@audits.get("/matrix")
def matrix(ctx: Access):
    views = {view["id"]: view for view in requests(ctx)}
    order = {request_id: index for index, request_id in enumerate(views)}
    items = sorted(listing(ctx, m.Item, m.Item.request_id.in_(list(views))), key=lambda item: (order.get(item["request_id"], 0), item["position"]))
    requirements = grouped(listing(ctx, m.ItemRequirement), "item_id")
    latest = latest_assessments(ctx)
    counts = evidence_counts(ctx)
    result = []
    for item in items:
        view = views[item["request_id"]]
        tally = counts.get(item["id"], Counter())
        result.append({
            **item, "letter_number": (view["letter"] or {}).get("number"), "request_code": view["legacy_code"],
            "due": view["due"], "deadline": view["deadline"], "assessment": latest.get(item["id"]),
            "requirements": [entry["text"] for entry in requirements.get(item["id"], [])],
            "evidence_count": tally["confirmada"], "proposed_count": tally["propuesta"],
            "imported_count": tally["importada"], "rejected_count": tally["rechazada"],
        })
    return result


@audits.get("/dashboard")
def dashboard(ctx: Access):
    directions = dict(ctx.db.execute(
        select(m.Correspondence.direction, func.count()).where(m.Correspondence.audit_id == ctx.audit_id,
                                                              m.Correspondence.annulled.is_(False))
        .group_by(m.Correspondence.direction)
    ).all())
    documents = dict(ctx.db.execute(
        select(m.Document.status, func.count()).where(m.Document.audit_id == ctx.audit_id, vigencia.visible_document())
        .group_by(m.Document.status)
    ).all())
    jobs = dict(ctx.db.execute(
        select(m.Job.status, func.count()).where(m.Job.audit_id == ctx.audit_id).group_by(m.Job.status)
    ).all())
    item_ids = list(ctx.db.scalars(vigencia.active_items(ctx).with_only_columns(m.Item.id)))
    latest = latest_assessments(ctx)
    cover = Counter(
        latest[item_id]["coverage"] if item_id in latest and not latest[item_id]["stale"]
        else "desactualizada" if item_id in latest else "pendiente"
        for item_id in item_ids
    )
    historic = Counter(status or "sin_estado" for status in ctx.db.scalars(
        vigencia.active_items(ctx).with_only_columns(m.Item.legacy_status)))
    relations = dict(ctx.db.execute(
        select(m.Evidence.state, func.count()).where(m.Evidence.audit_id == ctx.audit_id,
                                                     m.Evidence.request_id.in_(vigencia.active_request_ids(ctx)))
        .group_by(m.Evidence.state)
    ).all())
    reqs = requests(ctx)
    date_now = today()
    upcoming = sorted((request for request in reqs if request["due"] and request["due"] >= date_now),
                      key=lambda request: request["due"])
    return {
        "issued": directions.get("emitida", 0),
        "received": directions.get("recibida", 0),
        "requests": len(reqs), "items": len(item_ids), "documents": sum(documents.values()),
        "documents_by_status": documents,
        "indexed": documents.get("completo", 0),
        "historic_documents": documents.get("historico", 0),
        "pending_jobs": jobs.get("pendiente", 0) + jobs.get("procesando", 0),
        "exceptions": jobs.get("parcial", 0) + jobs.get("error", 0),
        "overdue": sum(request["deadline"] == "vencido" for request in reqs),
        "coverage": cover,
        "historic_status": historic,
        "relations": relations,
        "recent": correspondence(ctx, limit=5),
        "deadlines": upcoming[:5],
    }
