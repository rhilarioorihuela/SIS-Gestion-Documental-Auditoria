"""Feriados y días no laborables compartidos por todas las auditorías.

Cualquier cuenta los consulta. Los registran y actualizan la administración y quienes son jefe de
comisión o supervisor en alguna auditoría. Los vencimientos de cada auditoría se recalculan solos la próxima vez
que se consultan sus requerimientos (ver workflow.sync_due_dates).
"""

from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import extract, func, select

from . import models as m, schemas as s
from .feriados import REGIONS, national_holidays
from .security import CHIEF_ROLES, Account, account, session, set_scope
from .workflow import api, row

Person = Annotated[Account, Depends(account)]


def can_edit(db, person):
    if person.is_admin:
        return True
    set_scope(db, "user_id", person.id)
    return db.scalar(select(func.count()).select_from(m.Member)
                     .where(m.Member.user_id == person.id, m.Member.role.in_(CHIEF_ROLES))) > 0


def editor(person: Person, db=Depends(session)):
    if not can_edit(db, person):
        raise HTTPException(403, "Solo la administración, la jefatura y la supervisión actualizan los feriados.")
    return person, db


Editor = Annotated[tuple, Depends(editor)]


def duplicate(db, day, region, exclude=None):
    query = select(m.Holiday.id).where(m.Holiday.day == day, func.coalesce(m.Holiday.region, "") == (region or ""))
    if exclude:
        query = query.where(m.Holiday.id != exclude)
    if db.scalar(query):
        scope = f"la región {region}" if region else "el ámbito nacional"
        raise HTTPException(409, f"Ya existe un día registrado el {day:%d/%m/%Y} para {scope}.")


@api.get("/holidays")
def list_holidays(person: Person, year: int | None = None, db=Depends(session)):
    years = sorted(int(value) for value in db.scalars(select(extract("year", m.Holiday.day)).distinct()))
    query = select(m.Holiday).order_by(m.Holiday.day, m.Holiday.region.nulls_first())
    if year:
        query = query.where(extract("year", m.Holiday.day) == year)
    return {"items": [row(entry) for entry in db.scalars(query)], "years": years,
            "regions": list(REGIONS), "can_edit": can_edit(db, person)}


@api.post("/holidays", status_code=201)
def create_holiday(data: s.HolidayInput, edit: Editor):
    person, db = edit
    duplicate(db, data.day, data.region)
    entry = m.Holiday(**data.model_dump(), created_by=person.id)
    db.add(entry)
    db.flush()
    return row(entry)


@api.put("/holidays/{holiday_id}")
def update_holiday(holiday_id: str, data: s.HolidayInput, edit: Editor):
    person, db = edit
    entry = db.get(m.Holiday, holiday_id)
    if entry is None:
        raise HTTPException(404, "El día no está registrado.")
    duplicate(db, data.day, data.region, exclude=holiday_id)
    for key, value in data.model_dump().items():
        setattr(entry, key, value)
    entry.updated, entry.updated_by = m.now(), person.id
    db.flush()
    return row(entry)


@api.delete("/holidays/{holiday_id}")
def delete_holiday(holiday_id: str, edit: Editor):
    _, db = edit
    entry = db.get(m.Holiday, holiday_id)
    if entry is None:
        raise HTTPException(404, "El día no está registrado.")
    db.delete(entry)
    return {"deleted": holiday_id}


@api.post("/holidays/national")
def load_national(data: s.HolidayYear, edit: Editor):
    """Agrega los feriados nacionales del año que falten (no modifica los ya registrados)."""
    person, db = edit
    existing = set(db.scalars(select(m.Holiday.day).where(
        m.Holiday.region.is_(None), extract("year", m.Holiday.day) == data.year)))
    added = 0
    for day, name in national_holidays(data.year):
        if day not in existing:
            db.add(m.Holiday(day=day, name=name, kind="feriado", created_by=person.id))
            added += 1
    return {"added": added, "year": data.year}
