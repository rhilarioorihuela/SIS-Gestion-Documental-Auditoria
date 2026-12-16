"""Costos de IA: registro de cada consulta a Claude y tablero para la administración.

Cada consulta (también la que falla, porque Anthropic igual la cobra si llegó a procesarse) deja una fila en `ai_usage`
con la acción, el documento, las hojas procesadas, el modelo que realmente respondió, los tokens y el costo calculado con
la tarifa pública. El número de solicitud (request-id) permite cotejar cada fila con la consola de Anthropic.

El costo también se expresa en soles con el tipo de cambio SBS venta que publica el BCRP (serie PD04640PD, el mismo que
usa SUNAT): el del día de la consulta o, si ese día no hubo publicación (fin de semana, feriado o el día en curso), el
último publicado antes. Los tipos de cambio se descargan de la API pública del BCRP y se guardan en `exchange_rates`.

El registro va en una transacción propia: si la operación del usuario se revierte (por ejemplo, la IA respondió pero el
resultado no sirvió), el gasto igual queda anotado. Un fallo al anotar nunca interrumpe el trabajo del auditor.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import logging
import os
import ssl
import tempfile
import threading
import time as clock
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, insert, literal_column, select, text
from sqlalchemy.dialects.postgresql import insert as upsert
from starlette.background import BackgroundTask

from . import models as m
from .config import Session
from .security import Account, administrator, session, set_scope

logger = logging.getLogger("sigeda.costos")
router = APIRouter(prefix="/api/v1")
Admin = Annotated[Account, Depends(administrator)]
# Perú no tiene horario de verano: UTC-5 fijo (no depende de la base de zonas horarias del servidor).
LIMA = timezone(timedelta(hours=-5), "Lima")
LIMA_OFFSET = literal_column("INTERVAL '-05:00'")
PAGE_SIZE = 50
MAX_EXPORT = 100_000

# Tarifa pública en US$ por millón de tokens (entrada, salida). Si Anthropic cambia sus precios, se actualiza aquí.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
# Memoria temporal (caché) de Claude: guardar cuesta 1.25 veces la entrada (dura 5 minutos); releer, una fracción de ella.
CACHE_WRITE = 1.25
CACHE_READ = {"claude-haiku-5-5": 0.1, "claude-sonnet-5-5": 0.05, "claude-opus-5-5": 0.05}
MODEL_LABELS = {"claude-haiku-5-5": "Haiku 5.5", "claude-sonnet-5-5": "Sonnet 5.5", "claude-opus-5-5": "Opus 5.5"}
ACTIONS = {
    "oficio_emitido": "Leer oficio emitido",
    "documento_recibido": "Leer documento recibido",
    "anexo_puntos": "Relacionar anexo con los puntos",
    "pregunta_auditoria": "Analizar pregunta de auditoría",
}


BCRP_SERIES = "PD04640PD"  # Tipo de cambio - TC Sistema bancario SBS (S/ por US$) - Venta
BCRP_URL = "https://estadisticas.bcrp.gob.pe/estadisticas/series/api/{series}/json/{start}/{end}"
BCRP_SOURCE = "BCRP · TC SBS venta (PD04640PD)"
BCRP_RETRY_SECONDS = 1800  # como máximo un intento de descarga cada 30 minutos por proceso
SPANISH_MONTHS = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "set": 9,
                  "oct": 10, "nov": 11, "dic": 12}
_bcrp = {"at": None, "error": ""}
_bcrp_lock = threading.Lock()


@dataclass
class Meter:
    """Datos de la consulta que se anotan junto con su costo."""

    audit_id: str
    user_id: str | None
    action: str
    document_id: str | None = None
    document: str = ""
    pages: int | None = None


def price_of(model):
    """Tarifa del modelo; acepta nombres con sufijo de versión (claude-haiku-5-5-20261001)."""
    model = model or ""
    return next((price for name, price in PRICES.items() if model == name or model.startswith(name + "-")), None)


def model_label(model):
    return next((label for name, label in MODEL_LABELS.items() if model == name or (model or "").startswith(name + "-")),
                model or "—")


def cost_of(model, input_tokens, output_tokens, cache_read=0, cache_write=0):
    """Costo en US$. input_tokens es el total de entrada, incluidos los leídos y guardados en la memoria temporal."""
    price = price_of(model)
    if price is None:
        return None
    ratio = next((value for name, value in CACHE_READ.items() if model.startswith(name)), 0.1)
    charged = (input_tokens - cache_read - cache_write) + cache_read * ratio + cache_write * CACHE_WRITE
    return round((charged * price[0] + output_tokens * price[1]) / 1_000_000, 6)


def record(meter, model, input_tokens=0, output_tokens=0, request_id=None, error="", cache_read=0, cache_write=0):
    """Anota la consulta en una transacción propia. Devuelve el costo calculado (o None si el modelo no tiene tarifa)."""
    cost = cost_of(model, input_tokens, output_tokens, cache_read, cache_write)
    if meter is None:
        return cost
    try:
        with Session.begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '3s'"))
            set_scope(db, "audit_id", meter.audit_id)
            db.execute(insert(m.AIUsage).values(
                id=m.identity(), audit_id=meter.audit_id, user_id=meter.user_id or None, created=m.now(),
                action=meter.action[:40], document_id=meter.document_id, document=(meter.document or "")[:300],
                pages=meter.pages, model=(model or "")[:60], input_tokens=input_tokens or 0, output_tokens=output_tokens or 0,
                cache_read_tokens=cache_read, cache_write_tokens=cache_write,
                cost_usd=cost or 0, request_id=(request_id or None) and str(request_id)[:120], ok=not error,
                error=(error or "")[:300]))
    except Exception:  # el registro de costos nunca debe interrumpir el trabajo del auditor
        logger.warning("No se pudo anotar el costo de la consulta a la IA (%s)", meter.action, exc_info=True)
    return cost


# --- Tipo de cambio (BCRP) -------------------------------------------------------------------------
def parse_rates(payload):
    """Lee la respuesta de la API del BCRP: periodos «01.Dic.26» con su valor; «n.d.» (no disponible) se omite."""
    rates = []
    for period in (payload or {}).get("periods") or []:
        try:
            day, month, year = str(period["name"]).split(".")
            value = Decimal(str(period["values"][0]))
            moment = date(2000 + int(year) if len(year) == 2 else int(year), SPANISH_MONTHS[month[:3].lower()], int(day))
        except (KeyError, IndexError, ValueError, InvalidOperation):
            continue
        if Decimal("1") < value < Decimal("20"):  # descarta valores imposibles para S/ por US$
            rates.append((moment, value))
    return rates


def fetch_rates(start, end):
    import httpx
    import truststore

    url = BCRP_URL.format(series=BCRP_SERIES, start=start.isoformat(), end=end.isoformat())
    response = httpx.get(url, timeout=15.0, verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
                         headers={"User-Agent": "SADE/0.3"})
    response.raise_for_status()
    return parse_rates(response.json())


def refresh_rates(db, start):
    """Completa los tipos de cambio publicados desde `start` hasta hoy. Devuelve un aviso si no se pudo consultar al BCRP."""
    today = datetime.now(LIMA).date()
    first, last = db.execute(select(func.min(m.ExchangeRate.day), func.max(m.ExchangeRate.day))).one()
    if first is not None and first <= start and last >= today - timedelta(days=1):
        return ""
    with _bcrp_lock:
        if _bcrp["at"] is not None and clock.monotonic() - _bcrp["at"] < BCRP_RETRY_SECONDS:
            return _bcrp["error"]
        _bcrp["at"] = clock.monotonic()
    begin = start if first is None or first > start else min(start, last - timedelta(days=7))
    try:
        rates = fetch_rates(begin, today)
    except Exception as error:  # sin conexión o el BCRP no responde: se usa lo ya guardado
        logger.warning("No se pudo consultar el tipo de cambio del BCRP: %s", error)
        _bcrp["error"] = "No se pudo consultar el tipo de cambio del BCRP; se usa el último registrado."
        return _bcrp["error"]
    if rates:
        statement = upsert(m.ExchangeRate).values([{"day": day, "rate": rate, "source": BCRP_SOURCE, "fetched": m.now()}
                                                    for day, rate in rates])
        db.execute(statement.on_conflict_do_update(index_elements=["day"], set_={
            "rate": statement.excluded.rate, "source": statement.excluded.source, "fetched": statement.excluded.fetched}))
    _bcrp["error"] = ""
    return ""


# Tipo de cambio de cada consulta: el del día (hora de Lima) o el último publicado antes.
LIMA_DAY = func.date(func.timezone(LIMA_OFFSET, m.AIUsage.created))
RATE = (select(m.ExchangeRate.rate).where(m.ExchangeRate.day <= LIMA_DAY).order_by(m.ExchangeRate.day.desc()).limit(1)
        .correlate(m.AIUsage).scalar_subquery())


# --- Tablero (solo administración) ----------------------------------------------------------------
def bounds(since: date | None, until: date | None):
    """Fechas de Lima a instantes UTC: así el filtro usa el índice por fecha."""
    start = datetime.combine(since, time.min, LIMA) if since else None
    end = datetime.combine(until + timedelta(days=1), time.min, LIMA) if until else None
    return start, end


def filtered(query, since, until, audit_id):
    start, end = bounds(since, until)
    if start:
        query = query.where(m.AIUsage.created >= start)
    if end:
        query = query.where(m.AIUsage.created < end)
    if audit_id:
        query = query.where(m.AIUsage.audit_id == audit_id)
    return query


def admin_scope(db):
    set_scope(db, "is_admin", "true")


TOTALS = (
    func.count().label("calls"),
    func.count().filter(~m.AIUsage.ok).label("failed"),
    func.coalesce(func.sum(m.AIUsage.pages), 0).label("pages"),
    func.coalesce(func.sum(m.AIUsage.input_tokens), 0).label("input_tokens"),
    func.coalesce(func.sum(m.AIUsage.output_tokens), 0).label("output_tokens"),
    func.coalesce(func.sum(m.AIUsage.cost_usd), 0).label("cost_usd"),
    func.coalesce(func.sum(m.AIUsage.cost_usd * RATE), 0).label("cost_pen"),
)


def totals_view(row):
    return {"calls": row.calls, "failed": row.failed, "pages": int(row.pages), "input_tokens": int(row.input_tokens),
            "output_tokens": int(row.output_tokens), "cost_usd": float(row.cost_usd), "cost_pen": float(row.cost_pen)}


def grouped(db, key, since, until, audit_id, joins=(), label=None):
    query = select(key.label("key"), *([label.label("label")] if label is not None else []), *TOTALS).select_from(m.AIUsage)
    for table, condition in joins:
        query = query.outerjoin(table, condition)
    query = filtered(query, since, until, audit_id).group_by(key, *([label] if label is not None else []))
    rows = db.execute(query.order_by(func.sum(m.AIUsage.cost_usd).desc())).all()
    return [{"key": row.key, "label": getattr(row, "label", None) or row.key, **totals_view(row)} for row in rows]


def detail_query(since, until, audit_id):
    query = (select(m.AIUsage, m.Audit.code.label("audit_code"), m.User.name.label("user_name"), RATE.label("rate"))
             .outerjoin(m.Audit, m.Audit.id == m.AIUsage.audit_id).outerjoin(m.User, m.User.id == m.AIUsage.user_id))
    return filtered(query, since, until, audit_id).order_by(m.AIUsage.created.desc())


def item_view(usage, audit_code, user_name, rate):
    return {"id": usage.id, "created": usage.created.isoformat(), "audit_code": audit_code, "user": user_name,
            "action": usage.action, "action_label": ACTIONS.get(usage.action, usage.action), "document": usage.document,
            "pages": usage.pages, "model": usage.model, "model_label": model_label(usage.model), "cache_read_tokens": usage.cache_read_tokens,
            "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
            "cost_usd": float(usage.cost_usd), "rate": float(rate) if rate is not None else None,
            "cost_pen": float(usage.cost_usd * rate) if rate is not None else None, "request_id": usage.request_id, "ok": usage.ok, "error": usage.error}


Since = Annotated[date | None, Query(alias="desde")]
Until = Annotated[date | None, Query(alias="hasta")]
AuditFilter = Annotated[str | None, Query(alias="auditoria", max_length=36)]


def rates_for(db, since, until, audit_id):
    """Asegura los tipos de cambio del periodo consultado (desde la primera consulta registrada, si no hay fecha inicial)."""
    start = since or db.scalar(filtered(select(func.min(LIMA_DAY)), None, until, audit_id))
    if start is None:
        return ""
    return refresh_rates(db, start - timedelta(days=7))


def latest_rate(db, warning=""):
    row = db.execute(select(m.ExchangeRate).order_by(m.ExchangeRate.day.desc()).limit(1)).scalar_one_or_none()
    return {"rate": float(row.rate) if row else None, "day": row.day.isoformat() if row else None,
            "source": row.source if row else BCRP_SOURCE, "warning": warning}


def check_range(since, until):
    if since and until and until < since:
        raise HTTPException(422, "La fecha final es anterior a la inicial.")


@router.get("/admin/ai-costs")
def dashboard(admin: Admin, since: Since = None, until: Until = None, audit_id: AuditFilter = None,
              page: Annotated[int, Query(ge=1, le=10_000)] = 1, db=Depends(session)):
    """Resumen y detalle de las consultas a Claude. Todo se agrega en la base: no se cargan las filas en memoria."""
    check_range(since, until)
    admin_scope(db)
    warning = rates_for(db, since, until, audit_id)
    total = totals_view(db.execute(filtered(select(*TOTALS).select_from(m.AIUsage), since, until, audit_id)).one())
    month = func.date_trunc("month", func.timezone(LIMA_OFFSET, m.AIUsage.created))
    months = db.execute(filtered(select(month.label("month"), *TOTALS).select_from(m.AIUsage), since, until, audit_id)
                        .group_by(month).order_by(month.desc()).limit(24)).all()
    rows = db.execute(detail_query(since, until, audit_id).limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).all()
    actions = grouped(db, m.AIUsage.action, since, until, audit_id)
    for entry in actions:
        entry["label"] = ACTIONS.get(entry["key"], entry["key"])
    models = grouped(db, m.AIUsage.model, since, until, audit_id)
    for entry in models:
        entry["label"] = model_label(entry["key"])
    audits = db.execute(select(m.Audit.id, m.Audit.code).order_by(m.Audit.code)).all()
    return {
        "totals": total,
        "months": [{"month": row.month.date().isoformat()[:7], **totals_view(row)} for row in months],
        "by_action": actions,
        "by_model": models,
        "by_audit": grouped(db, m.AIUsage.audit_id, since, until, audit_id,
                            joins=[(m.Audit, m.Audit.id == m.AIUsage.audit_id)], label=m.Audit.code),
        "by_user": grouped(db, func.coalesce(m.AIUsage.user_id, ""), since, until, audit_id,
                           joins=[(m.User, m.User.id == m.AIUsage.user_id)], label=func.coalesce(m.User.name, "Proceso automático")),
        "items": [item_view(*row) for row in rows],
        "page": page, "page_size": PAGE_SIZE, "pages": max(1, -(-total["calls"] // PAGE_SIZE)),
        "prices": [{"model": MODEL_LABELS.get(name, name), "input": price[0], "output": price[1]} for name, price in PRICES.items()],
        "audits": [{"id": row.id, "code": row.code} for row in audits],
        "exchange": latest_rate(db, warning),
    }


@router.get("/admin/ai-costs.xlsx")
def export(admin: Admin, since: Since = None, until: Until = None, audit_id: AuditFilter = None, db=Depends(session)):
    """Detalle en Excel para cotejar con la facturación de Anthropic. Se escribe por filas (poca memoria)."""
    from openpyxl import Workbook

    check_range(since, until)
    admin_scope(db)
    rates_for(db, since, until, audit_id)
    book = Workbook(write_only=True)
    sheet = book.create_sheet("COSTOS_IA")
    sheet.append(["Fecha y hora (Lima)", "Auditoría", "Usuario", "Acción", "Documento", "Hojas", "Modelo", "Tokens de entrada",
                  "Tokens de salida", "Costo US$", "Tipo de cambio SBS venta (BCRP)", "Costo S/", "Resultado", "N.° de solicitud (Anthropic)"])
    rows = db.execute(detail_query(since, until, audit_id).limit(MAX_EXPORT).execution_options(yield_per=1000))
    for usage, audit_code, user_name, rate in rows:
        sheet.append([usage.created.astimezone(LIMA).replace(tzinfo=None), audit_code or "", user_name or "Proceso automático",
                      ACTIONS.get(usage.action, usage.action), usage.document, usage.pages, usage.model, usage.input_tokens,
                      usage.output_tokens, Decimal(usage.cost_usd), rate,
                      round(Decimal(usage.cost_usd) * rate, 6) if rate is not None else None, "Correcta" if usage.ok else f"Falló: {usage.error}",
                      usage.request_id or ""])
    handle, name = tempfile.mkstemp(suffix=".xlsx")
    os.close(handle)
    book.save(name)
    period = f"{since or 'inicio'}_a_{until or 'hoy'}"
    return FileResponse(name, filename=f"COSTOS_IA_{period}.xlsx", headers={"Cache-Control": "no-store"},
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        background=BackgroundTask(os.unlink, name))
