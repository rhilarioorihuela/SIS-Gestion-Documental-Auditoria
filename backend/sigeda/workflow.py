from collections import Counter
from datetime import datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from . import models as m, schemas as s
from .security import Scope, authorized, current_user, session, set_scope

api = APIRouter(prefix="/api/v1")
audits = APIRouter(prefix="/api/v1/audits/{audit_id}")
Access = Annotated[Scope, Depends(authorized)]
Account = Annotated[str, Depends(current_user)]


def row(record, exclude=()):
    if record is None:
        return None
    return {column.key: getattr(record, column.key) for column in record.__table__.columns if column.key not in exclude}


def listing(ctx, model, *filters, order=None):
    query = ctx.query(model).where(*filters)
    return [row(record) for record in ctx.db.scalars(query.order_by(order) if order is not None else query)]


def settings(ctx):
    return ctx.db.scalar(ctx.query(m.Settings))


def log(ctx, action, target):
    ctx.add(m.AuditLog, actor_id=ctx.user_id, action=action, target=target)


def business_due(notified, days, holidays):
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


@api.get("/audits")
def list_audits(user_id: Account, db=Depends(session)):
    set_scope(db, "user_id", user_id)
    records = db.execute(
        select(m.Audit, m.Member.role).join(m.Member, m.Member.audit_id == m.Audit.id)
        .where(m.Member.user_id == user_id).order_by(m.Audit.code)
    )
    return [{**row(audit), "role": role} for audit, role in records]


@api.post("/audits", status_code=201)
def create_audit(data: s.AuditInput, user_id: Account, db=Depends(session)):
    audit_id = m.identity()
    set_scope(db, "user_id", user_id)
    set_scope(db, "audit_id", audit_id)
    audit = m.Audit(id=audit_id, **data.model_dump())
    db.add(audit)
    db.flush()
    ctx = Scope(db, audit_id, user_id, "jefe")
    ctx.add(m.Member, user_id=user_id, role="jefe")
    ctx.add(m.Settings)
    log(ctx, "auditoria_creada", audit_id)
    return {**row(audit), "role": "jefe"}


@audits.get("/settings")
def get_settings(ctx: Access):
    from .providers import provider_status

    return {**row(settings(ctx), ("drive_root",)), "role": ctx.role, **provider_status(settings(ctx))}


@audits.put("/settings/calendar")
def calendar(data: s.CalendarInput, ctx: Access):
    if ctx.role != "jefe":
        raise HTTPException(403, "Se requiere el rol de jefe de comisión.")
    current = ctx.db.scalar(ctx.query(m.Settings).with_for_update())
    values = sorted({holiday.isoformat() for holiday in data.holidays})
    if current.holidays != values:
        current.holidays = values
        current.calendar_version += 1
    log(ctx, "calendario_actualizado", current.id)
    return row(current, ("drive_root",))


@audits.get("/members")
def members(ctx: Access):
    query = select(m.Member, m.User.name, m.User.email).join(m.User, m.User.id == m.Member.user_id)
    return [{**row(member), "name": name, "email": email} for member, name, email in ctx.db.execute(
        query.where(m.Member.audit_id == ctx.audit_id).order_by(m.User.name)
    )]


@audits.post("/members", status_code=201)
def add_member(data: s.MemberInput, ctx: Access):
    if ctx.role != "jefe":
        raise HTTPException(403, "Se requiere el rol de jefe de comisión.")
    person = ctx.db.scalar(select(m.User).where(m.User.email == data.email.lower()))
    if person is None:
        raise HTTPException(404, "No existe una cuenta con ese correo.")
    member = ctx.add(m.Member, user_id=person.id, role=data.role)
    log(ctx, "miembro_agregado", member.id)
    return row(member)


@audits.get("/correspondence")
def correspondence(ctx: Access, direction: str | None = None):
    filters = [m.Correspondence.direction == direction] if direction else []
    letters = listing(ctx, m.Correspondence, *filters, order=m.Correspondence.issued.desc().nulls_last())
    receipts = listing(ctx, m.Receipt, order=m.Receipt.received.desc().nulls_last())
    links = listing(ctx, m.CorrespondenceLink)
    for letter in letters:
        letter["receipts"] = [event for event in receipts if event["letter_id"] == letter["id"]]
        letter["links"] = [link for link in links if link["source_id"] == letter["id"]]
    return letters


@audits.post("/correspondence", status_code=201)
def create_letter(data: s.LetterInput, ctx: Access):
    letter = ctx.add(m.Correspondence, direction="emitida", **data.model_dump())
    log(ctx, "comunicacion_emitida", letter.id)
    return row(letter)


@audits.post("/responses", status_code=201)
def create_response(data: s.ResponseInput, ctx: Access):
    requirements = [ctx.get(m.Request, str(value)) for value in dict.fromkeys(data.request_ids)]
    letter = ctx.add(m.Correspondence, direction="recibida", **data.letter.model_dump())
    receipt = ctx.add(m.Receipt, letter_id=letter.id, **data.receipt.model_dump())
    for letter_id in {request.letter_id for request in requirements}:
        ctx.add(m.CorrespondenceLink, source_id=letter.id, target_id=letter_id)
    for request in ctx.db.scalars(ctx.query(m.Request).where(
        m.Request.letter_id.in_({request.letter_id for request in requirements})
    )):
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


def request_view(ctx, request, with_items=False):
    letter = ctx.get(m.Correspondence, request.letter_id)
    notification = ctx.db.scalar(ctx.query(m.Notification).where(m.Notification.request_id == request.id))
    extensions = listing(ctx, m.Extension, m.Extension.request_id == request.id, order=m.Extension.created)
    date_now = today()
    grants = [ext for ext in extensions if ext["decision"] == "concedida" and ext["effective"] <= date_now]
    active = max(grants, key=lambda ext: (ext["effective"], ext["created"])) if grants else None
    due = active["granted_due"] if active else request.original_due
    result = {**row(request), "letter": row(letter), "notification": row(notification), "extensions": extensions,
              "due": due, "deadline": "sin_notificar" if due is None else "vencido" if due < date_now else "vigente"}
    if with_items:
        result["items"] = listing(ctx, m.Item, m.Item.request_id == request.id, order=(m.Item.position))
        requirements = listing(ctx, m.ItemRequirement)
        for item in result["items"]:
            item["requirements"] = [r["text"] for r in requirements if r["item_id"] == item["id"]]
        result["responses"] = []
        for link in listing(ctx, m.CorrespondenceLink, m.CorrespondenceLink.target_id == letter.id):
            response = row(ctx.get(m.Correspondence, link["source_id"]))
            response["receipts"] = listing(ctx, m.Receipt, m.Receipt.letter_id == response["id"])
            for receipt in response["receipts"]:
                receipt["late"] = receipt["received"] > due if due and receipt["received"] else None
            result["responses"].append(response)
    return result


@audits.get("/requests")
def requests(ctx: Access):
    return [request_view(ctx, request) for request in ctx.db.scalars(ctx.query(m.Request))]


@audits.post("/requests", status_code=201)
def create_request(data: s.RequirementInput, ctx: Access):
    if not data.letter.number:
        raise HTTPException(422, "Indique el número de oficio.")
    letter = ctx.add(m.Correspondence, direction="emitida", **data.letter.model_dump())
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
    if ctx.db.scalar(ctx.query(m.Request).where(m.Request.id == request_id).with_for_update()) is None:
        raise HTTPException(404, "Requerimiento no disponible.")
    parent_id = str(data.parent_id) if data.parent_id else None
    validate_parent(ctx, request_id, parent_id)
    position = ctx.db.scalar(select(func.max(m.Item.position)).where(
        m.Item.audit_id == ctx.audit_id, m.Item.request_id == request_id,
    )) or 0
    item = ctx.add(m.Item, request_id=request_id, numeral=data.numeral, text=data.text,
                   parent_id=parent_id, position=position + 1)
    replace_requirements(ctx, item.id, data.requirements)
    log(ctx, "numeral_creado", item.id)
    return {**row(item), "requirements": data.requirements}


@audits.put("/request-items/{item_id}")
def edit_item(item_id: str, data: s.ItemInput, ctx: Access):
    item = ctx.get(m.Item, item_id)
    ctx.db.scalar(ctx.query(m.Request).where(m.Request.id == item.request_id).with_for_update())
    ctx.db.refresh(item)
    parent_id = str(data.parent_id) if data.parent_id else None
    validate_parent(ctx, item.request_id, parent_id, item.id)
    previous = [r["text"] for r in listing(ctx, m.ItemRequirement, m.ItemRequirement.item_id == item.id)]
    item.revisions = [*item.revisions, {"numeral": item.numeral, "text": item.text, "parent_id": item.parent_id,
                                      "requirements": previous, "at": m.now().isoformat(), "by": ctx.user_id}]
    item.numeral, item.text, item.parent_id = data.numeral, data.text, parent_id
    replace_requirements(ctx, item.id, data.requirements)
    stale(ctx, item.request_id, item.id)
    log(ctx, "numeral_editado", item.id)
    return {**row(item), "requirements": data.requirements}


@audits.put("/requests/{request_id}/notification")
def notify(request_id: str, data: s.NotificationInput, ctx: Access):
    request = ctx.db.scalar(ctx.query(m.Request).where(m.Request.id == request_id).with_for_update())
    if request is None:
        raise HTTPException(404, "Requerimiento no disponible.")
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
    calendar = settings(ctx)
    request.original_due = request.explicit_due or business_due(data.effective, request.business_days, calendar.holidays)
    request.calendar_version = calendar.calendar_version
    log(ctx, "cargo_registrado", request.id)
    return request_view(ctx, request, True)


@audits.post("/requests/{request_id}/extensions", status_code=201)
def extend(request_id: str, data: s.ExtensionInput, ctx: Access):
    request = ctx.get(m.Request, request_id)
    if data.decision == "concedida":
        if not data.effective or not data.granted_due or request.original_due is None:
            raise HTTPException(422, "La concesión requiere notificación, vencimiento y plazo original.")
        if data.granted_due < max(data.effective, request.original_due):
            raise HTTPException(422, "El nuevo vencimiento es anterior al plazo original o a la concesión.")
    elif data.granted_due:
        raise HTTPException(422, "Solo una concesión registra un nuevo vencimiento.")
    extension = ctx.add(m.Extension, request_id=request_id, **data.model_dump())
    log(ctx, "ampliacion_registrada", extension.id)
    return row(extension)


def evidence_view(ctx, relation):
    document = ctx.get(m.Document, relation.document_id)
    chunk = ctx.get(m.Chunk, relation.chunk_id) if relation.chunk_id else None
    return {**row(relation), "document_name": document.name, "document_sha256": document.sha256, "chunk": row(chunk)}


@audits.get("/request-items/{item_id}/evidence")
def evidence(item_id: str, ctx: Access):
    ctx.get(m.Item, item_id)
    return [evidence_view(ctx, relation) for relation in ctx.db.scalars(
        ctx.query(m.Evidence).where(m.Evidence.item_id == item_id).order_by(m.Evidence.created)
    )]


def create_evidence(ctx, request_id, item_id, data):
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
    relation.state, relation.justification = data.state, data.justification
    relation.reviewer_id = ctx.user_id if data.state != "propuesta" else None
    stale(ctx, relation.request_id, relation.item_id)
    log(ctx, "evidencia_revisada", relation.id)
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
    log(ctx, "cobertura_registrada", record.id)
    return row(record)


@audits.get("/matrix")
def matrix(ctx: Access):
    items = listing(ctx, m.Item, order=m.Item.position)
    views = {view["id"]: view for view in requests(ctx)}
    relations = listing(ctx, m.Evidence)
    requirements = listing(ctx, m.ItemRequirement)
    records = listing(ctx, m.Assessment, order=m.Assessment.number)
    latest = {record["item_id"]: record for record in records}
    return [
        {**item, "letter_number": views[item["request_id"]]["letter"]["number"], "due": views[item["request_id"]]["due"],
         "deadline": views[item["request_id"]]["deadline"], "assessment": latest.get(item["id"]),
         "requirements": [r["text"] for r in requirements if r["item_id"] == item["id"]],
         "evidence_count": sum(r["item_id"] == item["id"] and r["state"] == "confirmada" for r in relations),
         "proposed_count": sum(r["item_id"] == item["id"] and r["state"] == "propuesta" for r in relations)}
        for item in items
    ]


@audits.get("/dashboard")
def dashboard(ctx: Access):
    letters = correspondence(ctx)
    reqs = requests(ctx)
    items = matrix(ctx)
    documents = listing(ctx, m.Document, order=m.Document.created.desc())
    jobs = listing(ctx, m.Job)
    cover = Counter(
        item["assessment"]["coverage"] if item["assessment"] and not item["assessment"]["stale"] else "pendiente"
        for item in items
    )
    return {
        "issued": sum(letter["direction"] == "emitida" for letter in letters),
        "received": sum(letter["direction"] == "recibida" for letter in letters),
        "requests": len(reqs), "items": len(items), "documents": len(documents),
        "indexed": sum(document["status"] == "completo" for document in documents),
        "pending_jobs": sum(job["status"] in ("pendiente", "procesando") for job in jobs),
        "exceptions": sum(job["status"] in ("parcial", "error") for job in jobs),
        "overdue": sum(request["deadline"] == "vencido" for request in reqs),
        "coverage": cover,
        "recent": letters[:5],
        "deadlines": sorted((request for request in reqs if request["due"]), key=lambda r: r["due"])[:5],
    }
