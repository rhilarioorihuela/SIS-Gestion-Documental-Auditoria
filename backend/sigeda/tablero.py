"""Tablero de entregables: partes con peso, tareas por persona, avance diario, limitaciones y conformidad.

Reglas acordadas con el usuario (16/12/2026):
- El avance de una parte lo registra solo su responsable (hasta 100 %); la conformidad la da la jefatura de la comisión.
- Las tareas miden el cumplimiento de cada persona y no cambian el avance de la parte.
- La etapa no se cierra con el tablero por debajo de 90 %; desde 90 % se abre el tablero de la etapa siguiente aunque la
  etapa no esté cerrada, y el tablero de una etapa cerrada se sigue completando.
"""

from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import func, select

from . import models as m, schemas as s
from .workflow import Access, audit_calendar, audits, log, today

THRESHOLD = 90  # avance mínimo para cerrar la etapa y para abrir el tablero siguiente
BEHIND = 10     # puntos por debajo de lo esperado para avisar que una parte va atrasada
BOARDS = tuple(m.DELIVERABLES)
Stage = Literal["planeamiento", "planificacion", "ejecucion", "elaboracion_informe"]
Title = Annotated[str, Field(min_length=3, max_length=300)]

# Punto de partida editable: estructura de cada entregable según los cronogramas de la comisión. Los pesos son una propuesta.
TEMPLATES = {
    "planeamiento": [
        ("I. Antecedentes", 5, ["Introducción y referencia a la orden de servicio", "Objetivo del estudio previo"]),
        ("II. Diseño del estudio previo", 10, ["Alcance: nivel de gobierno, periodo y ámbito", "Métodos de análisis y fuentes de información"]),
        ("III. Descripción de la materia general", 25, [
            "Descripción de la materia general", "Marco normativo", "Objetivos y metas (ODS, políticas y planes)",
            "Presupuesto asignado y ejecutado", "Roles de las entidades y dependencias", "Análisis de metas e indicadores",
            "Cadena de valor, proceso o diagrama de flujo"]),
        ("IV. Resultados del estudio previo", 35, [
            "Selección de la materia de control", "Materialidad económica", "Materialidad social",
            "Indicadores, metas y objetivos de la materia de control", "Descripción de la materia de control", "Mapa de actores",
            "Requerimiento de información a la entidad", "Entrevistas o herramienta para confirmar el problema",
            "Posibles problemas de auditoría (árbol de problemas)"]),
        ("V. Auditabilidad de la materia de control", 15, [
            "Relevancia", "Criterios de auditoría disponibles", "Métodos e información disponibles", "Recursos y capacidades",
            "Intervenciones del Sistema Nacional de Control", "Estudios similares", "Riesgo de corrupción",
            "Recomendación sobre la viabilidad de la auditoría"]),
        ("Revisión, ajustes y firma", 10, ["Revisión de pares", "Revisión del supervisor", "Ajustes", "Presentación y firma"]),
    ],
    "planificacion": [
        ("I. Introducción", 5, ["Redacción de la introducción"]),
        ("II. Materia de control", 25, ["Descripción de la materia de control", "Actores", "Presupuesto", "Determinación del problema de auditoría"]),
        ("III. Alcance de la auditoría", 15, ["Objetivo de auditoría", "Enfoque", "Preguntas de auditoría", "Alcance"]),
        ("IV. Metodología", 25, ["Criterios y base normativa", "Métodos de recopilación de información", "Métodos de análisis de información",
                                 "Selección y tamaño de la muestra", "Riesgos o limitaciones"]),
        ("V. Organización de la auditoría", 5, ["Recursos de personal", "Cronograma de trabajo", "Presupuesto de la auditoría"]),
        ("Anexos: matriz de planificación y matriz de procedimientos", 15, ["Matriz de planificación", "Matriz de procedimientos"]),
        ("Revisión, ajustes y firma", 10, ["Revisión de pares", "Revisión del supervisor", "Alineamiento de objetivos, preguntas y procedimientos",
                                           "Ajustes", "Presentación y firma"]),
    ],
    "ejecucion": [
        ("Desdoble de los procedimientos", 10, ["Actividades, información, instrumentos e indicadores", "Revisión del desdoble"]),
        ("Requerimientos e instrumentos de recojo", 10, ["Información por requerir", "Elaboración de instrumentos"]),
        ("Trabajo de campo", 15, ["Coordinaciones y viáticos", "Comisión de servicios y aplicación de instrumentos"]),
        ("Desarrollo de los procedimientos", 30, ["Análisis de la información recibida", "Exposición de hallazgos y limitaciones"]),
        ("Redacción de los resultados preliminares", 25, ["Elaboración de resultados", "Capítulos generales del informe"]),
        ("Revisión, ajustes y notificación", 10, ["Revisión de pares", "Revisión del supervisor", "Levantamiento de observaciones",
                                                  "Notificación del Informe Preliminar"]),
    ],
    "elaboracion_informe": [
        ("Culminación de procedimientos y ajuste de resultados", 25, ["Procedimientos pendientes", "Ajustes a los resultados"]),
        ("Evaluación de los comentarios de los gestores", 25, ["Evaluación de comentarios"]),
        ("Conclusiones y recomendaciones", 15, ["Conclusiones", "Recomendaciones"]),
        ("Redacción final del informe", 20, ["Resumen ejecutivo", "Redacción final", "Tablas, figuras, bibliografía y anexos"]),
        ("Revisión final y notificación", 10, ["Revisión de pares", "Revisión del supervisor", "Ajustes", "Notificación del informe"]),
        ("Papeles de trabajo", 5, ["Archivo permanente y de planificación", "Archivo de la auditoría", "Archivo de correspondencia",
                                   "Archivo resumen", "Remisión al archivo central"]),
    ],
}


# --- Entradas ----------------------------------------------------------------------------------
class PartInput(s.Input):
    title: Title
    responsible_id: str | None = Field(default=None, max_length=36)
    start: date | None = None
    end: date | None = None
    reason: str = Field(default="", max_length=1000)  # obligatorio al mover fechas ya fijadas


class WeightInput(s.Input):
    id: str = Field(max_length=36)
    weight: float = Field(ge=0, le=100, multiple_of=0.5)


class WeightsInput(s.Input):
    weights: list[WeightInput] = Field(min_length=1, max_length=60)


class TaskInput(s.Input):
    title: Annotated[str, Field(min_length=3, max_length=500)]
    assignee_id: str | None = Field(default=None, max_length=36)
    start: date | None = None
    end: date | None = None


class DoneInput(s.Input):
    done: bool


class EntryInput(s.Input):
    day: date | None = None
    progress: int | None = Field(default=None, ge=0, le=100)
    text: Annotated[str, Field(min_length=3, max_length=4000)]
    limitation: str = Field(default="", max_length=3000)


class TextInput(s.Input):
    text: Annotated[str, Field(min_length=3, max_length=3000)]


class ObserveInput(TextInput):
    progress: int = Field(default=90, ge=0, le=99)


# --- Cálculos ----------------------------------------------------------------------------------
def business_days(start, end, holidays):
    """Días hábiles entre dos fechas, incluidas ambas."""
    count, day = 0, start
    while day <= end:
        count += day.weekday() < 5 and day.isoformat() not in holidays
        day += timedelta(days=1)
    return count


def expected(start, end, day, holidays):
    """Porcentaje que debería llevar una parte al cierre del día, en proporción a sus días hábiles."""
    if start is None or end is None or day < start:
        return 0
    if day >= end:
        return 100
    total = business_days(start, end, holidays)
    return round(100 * business_days(start, day, holidays) / total) if total else 0


def status(part):
    if part.validated_at:
        return "terminada"
    if part.progress >= 100:
        return "en_revision"
    if part.observed:
        return "observada"
    return "en_proceso" if part.started or part.progress else "por_iniciar"


def parts_of(ctx, stage=None):
    query = ctx.query(m.BoardPart).where(~m.BoardPart.archived)
    if stage:
        query = query.where(m.BoardPart.stage == stage)
    return list(ctx.db.scalars(query.order_by(m.BoardPart.position, m.BoardPart.created)))


def tasks_of(ctx, parts):
    return list(ctx.db.scalars(ctx.query(m.BoardTask).where(
        ~m.BoardTask.archived, m.BoardTask.part_id.in_([part.id for part in parts])
    ).order_by(m.BoardTask.position, m.BoardTask.created)))


def board_progress(parts):
    """Avance del entregable: suma de peso por avance. Se trunca a un decimal para no mostrar 90 % antes de llegar."""
    return int(sum(part.weight * part.progress for part in parts) / 10 + 1e-9) / 10


def summaries(ctx):
    """Los cuatro tableros: avance real y esperado, y cuál puede trabajarse."""
    audit = ctx.db.get(m.Audit, ctx.audit_id)
    holidays, _ = audit_calendar(ctx)
    day, everything, result, previous = today(), parts_of(ctx), [], None
    for stage in BOARDS:
        parts = [part for part in everything if part.stage == stage]
        reached = m.STAGES.index(stage) <= max(m.STAGES.index(audit.stage), 1)
        ready = previous is not None and previous["open"] and previous["progress"] >= THRESHOLD
        previous = {
            "stage": stage, "label": m.STAGE_LABELS[stage], "deliverable": m.DELIVERABLES[stage], "parts": len(parts),
            "weight": round(sum(part.weight for part in parts), 2), "progress": board_progress(parts),
            "expected": round(sum(part.weight * expected(part.start, part.end, day, holidays) for part in parts) / 100, 1),
            "to_validate": sum(status(part) == "en_revision" for part in parts),
            "open": reached or ready or bool(parts), "current": stage == audit.stage,
            "closed": m.STAGES.index(stage) < m.STAGES.index(audit.stage),
        }
        result.append(previous)
    return result


def check_closing(ctx, stage):
    """Impide cerrar la etapa si su tablero existe y no llega al mínimo acordado."""
    parts = parts_of(ctx, stage)
    if parts and board_progress(parts) < THRESHOLD:
        raise HTTPException(409, f"El tablero del {m.DELIVERABLES[stage]} va en {board_progress(parts):g} %. "
                                 f"La etapa se puede cerrar desde {THRESHOLD} %.")


# --- Vistas ------------------------------------------------------------------------------------
def names_of(ctx, ids):
    return dict(ctx.db.execute(select(m.User.id, m.User.name).where(m.User.id.in_([one for one in ids if one]))).tuples().all())


def commission(ctx):
    order = {role: index for index, role in enumerate(m.ROLES)}
    people = [{"id": member.user_id, "name": name, "role": member.role} for member, name in ctx.db.execute(
        select(m.Member, m.User.name).join(m.User, m.User.id == m.Member.user_id).where(m.Member.audit_id == ctx.audit_id))]
    return sorted(people, key=lambda person: (order[person["role"]], person["name"]))


def task_view(task, names, day):
    return {"id": task.id, "part_id": task.part_id, "title": task.title, "assignee_id": task.assignee_id,
            "assignee": names.get(task.assignee_id), "start": task.start, "end": task.end, "done_on": task.done_on,
            "late": bool(task.end and (task.done_on or day) > task.end)}


def entry_view(entry, names, parts=None):
    view = {"id": entry.id, "part_id": entry.part_id, "kind": entry.kind, "day": entry.day, "progress": entry.progress,
            "text": entry.text, "limitation": entry.limitation, "resolution": entry.resolution,
            "resolved_by": names.get(entry.resolved_by), "resolved_at": entry.resolved_at,
            "author_id": entry.author_id, "author": names.get(entry.author_id), "created": entry.created}
    if parts is not None:
        part = parts[entry.part_id]
        view |= {"part": part.title, "stage": part.stage, "deliverable": m.DELIVERABLES[part.stage]}
    return view


def part_view(ctx, part, tasks, names, entries, day, holidays, members):
    state, goal = status(part), expected(part.start, part.end, day, holidays)
    alert = None
    if part.progress < 100 and part.end and part.end < day:
        alert = "vencida"
    elif part.progress < 100 and goal - part.progress > BEHIND:
        alert = "atrasada"
    mine = [task for task in tasks if task.part_id == part.id]
    reports = [entry for entry in entries if entry.part_id == part.id]
    return {
        "id": part.id, "stage": part.stage, "title": part.title, "weight": part.weight, "status": state,
        "responsible_id": part.responsible_id, "responsible": names.get(part.responsible_id),
        "responsible_left": bool(part.responsible_id) and part.responsible_id not in members,
        "start": part.start, "end": part.end, "first_start": part.first_start, "first_end": part.first_end,
        "rescheduled": (part.start, part.end) != (part.first_start, part.first_end),
        "progress": part.progress, "expected": goal, "alert": alert,
        "validated_by": names.get(part.validated_by), "validated_at": part.validated_at,
        "last_report": max((entry.day for entry in reports if entry.kind == "avance"), default=None),
        "limitations": sum(bool(entry.limitation) and entry.resolved_at is None for entry in reports),
        "comments": sum(entry.kind == "comentario" and entry.resolved_at is None for entry in reports),
        "tasks": [task_view(task, names, day) for task in mine],
        "can_report": state != "terminada" and (part.responsible_id == ctx.user_id
                                                or any(task.assignee_id == ctx.user_id for task in mine)),
        "is_responsible": part.responsible_id == ctx.user_id,
    }


def board_view(ctx, stage):
    ctx.db.flush()
    parts, day = parts_of(ctx, stage), today()
    tasks, (holidays, _) = tasks_of(ctx, parts), audit_calendar(ctx)
    entries = list(ctx.db.scalars(ctx.query(m.BoardEntry).where(m.BoardEntry.part_id.in_([part.id for part in parts]))))
    people = commission(ctx)
    names = names_of(ctx, {part.responsible_id for part in parts} | {part.validated_by for part in parts}
                     | {task.assignee_id for task in tasks})
    members = {person["id"] for person in people}
    return {
        "summary": next(one for one in summaries(ctx) if one["stage"] == stage), "today": day, "threshold": THRESHOLD,
        "parts": [part_view(ctx, part, tasks, names, entries, day, holidays, members) for part in parts],
        "commission": people, "people": compliance(people, parts, tasks, entries, day),
        "me": ctx.user_id, "can_manage": ctx.can_correct, "can_validate": ctx.role in ("jefe", "supervisor"),
    }


def compliance(people, parts, tasks, entries, day):
    """Cumplimiento individual: partes a cargo, tareas cumplidas y último registro."""
    result = []
    for person in people:
        own = [part for part in parts if part.responsible_id == person["id"]]
        weight = sum(part.weight for part in own)
        jobs = [task for task in tasks if task.assignee_id == person["id"]]
        done = [task for task in jobs if task.done_on]
        result.append(person | {
            "parts": len(own), "weight": round(weight, 2),
            "parts_progress": round(sum(part.weight * part.progress for part in own) / weight) if weight else None,
            "parts_late": sum(bool(part.end and part.end < day and part.progress < 100) for part in own),
            "tasks": len(jobs), "tasks_done": len(done),
            "tasks_on_time": sum(task.end is None or task.done_on <= task.end for task in done),
            "tasks_late": sum(bool(task.end and task.end < day and not task.done_on) for task in jobs),
            "last_report": max((entry.day for entry in entries if entry.author_id == person["id"] and entry.kind == "avance"), default=None),
        })
    return result


# --- Validaciones ------------------------------------------------------------------------------
def require_manager(ctx):
    if not ctx.can_correct:
        raise HTTPException(403, "Solo el jefe de comisión, el supervisor o la administración organizan el tablero.")


def require_open(ctx, stage):
    boards = summaries(ctx)
    position = BOARDS.index(stage)
    if not boards[position]["open"]:
        before = boards[position - 1]
        raise HTTPException(409, f"El tablero del {boards[position]['deliverable']} se abre cuando el del {before['deliverable']} "
                                 f"llegue a {THRESHOLD} % (va en {before['progress']:g} %) o se cierre esa etapa.")


def check_member(ctx, user_id):
    if user_id and ctx.db.scalar(select(m.Member.id).where(m.Member.audit_id == ctx.audit_id, m.Member.user_id == user_id)) is None:
        raise HTTPException(422, "La persona elegida no integra la comisión vigente.")


def check_dates(start, end):
    if (start is None) != (end is None):
        raise HTTPException(422, "Indique la fecha inicial y la fecha final.")
    if start and end < start:
        raise HTTPException(422, "La fecha final no puede ser anterior a la inicial.")
    if start and (end - start).days > 1100:
        raise HTTPException(422, "Revise las fechas: el plazo supera los tres años.")


def get_part(ctx, part_id):
    part = ctx.db.scalar(ctx.query(m.BoardPart).where(m.BoardPart.id == part_id, ~m.BoardPart.archived).with_for_update())
    if part is None:
        raise HTTPException(404, "Esa parte ya no está en el tablero.")
    return part


def get_task(ctx, task_id):
    task = ctx.get(m.BoardTask, task_id)
    if task.archived:
        raise HTTPException(404, "Esa tarea ya no está en el tablero.")
    return task, get_part(ctx, task.part_id)


def require_organizer(ctx, part):
    """Las tareas las organiza la jefatura o el responsable de la parte."""
    if not ctx.can_correct and part.responsible_id != ctx.user_id:
        raise HTTPException(403, "Las tareas las organiza la jefatura o el responsable de la parte.")


def next_position(ctx, table, *conditions):
    return (ctx.db.scalar(select(func.max(table.position)).where(table.audit_id == ctx.audit_id, *conditions)) or 0) + 1


# --- Rutas: tablero ----------------------------------------------------------------------------
@audits.get("/board")
def boards(ctx: Access):
    return summaries(ctx)


@audits.get("/board/meeting")
def meeting(ctx: Access, day: date | None = None):
    """Reunión del día: qué registró cada persona, quién falta y qué limitaciones esperan decisión, en todas las etapas."""
    day = day or today()
    parts = parts_of(ctx)
    index, tasks, people = {part.id: part for part in parts}, tasks_of(ctx, parts), commission(ctx)
    entries = list(ctx.db.scalars(ctx.query(m.BoardEntry).where(m.BoardEntry.part_id.in_(list(index))).order_by(
        m.BoardEntry.day, m.BoardEntry.created)))
    names = names_of(ctx, {entry.author_id for entry in entries} | {entry.resolved_by for entry in entries})
    holidays, _ = audit_calendar(ctx)
    workday = day.weekday() < 5 and day.isoformat() not in holidays
    level = {}
    for entry in entries:  # avance de cada parte al inicio del día consultado
        if entry.progress is not None and entry.day < day:
            level[entry.part_id] = entry.progress
    expecting = {part.responsible_id for part in parts if part.start and part.start <= day and level.get(part.id, 0) < 100}
    for task in tasks:
        start = task.start or index[task.part_id].start
        if start and start <= day and (task.done_on is None or task.done_on >= day):
            expecting.add(task.assignee_id)
    reports = [entry for entry in entries if entry.kind == "avance" and entry.day == day]
    present = {person["id"] for person in people}
    return {
        "day": day, "today": today(), "workday": workday,
        "people": [person | {"expected": workday and person["id"] in expecting, "entries": [
            entry_view(entry, names, index) for entry in reports if entry.author_id == person["id"]]} for person in people],
        "others": [entry_view(entry, names, index) for entry in reports if entry.author_id not in present],
        "limitations": [entry_view(entry, names, index) for entry in entries
                        if entry.limitation and entry.day <= day and entry.resolved_at is None],
        "can_decide": ctx.role in ("jefe", "supervisor"),
    }


@audits.get("/board/{stage}")
def board(stage: Stage, ctx: Access):
    return board_view(ctx, stage)


@audits.post("/board/{stage}/template", status_code=201)
def use_template(stage: Stage, ctx: Access):
    require_manager(ctx)
    ctx.db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"tablero:{ctx.audit_id}"))))  # dos clics no lo duplican
    require_open(ctx, stage)
    if parts_of(ctx, stage):
        raise HTTPException(409, "El tablero ya tiene partes.")
    for position, (title, weight, tasks) in enumerate(TEMPLATES[stage], 1):
        part = ctx.add(m.BoardPart, stage=stage, position=position, title=title, weight=weight)
        for order, task in enumerate(tasks, 1):
            ctx.add(m.BoardTask, part_id=part.id, position=order, title=task)
    log(ctx, "tablero_creado", ctx.audit_id, stage=stage)
    return board_view(ctx, stage)


@audits.put("/board/{stage}/weights")
def set_weights(stage: Stage, data: WeightsInput, ctx: Access):
    require_manager(ctx)
    parts, weights = {part.id: part for part in parts_of(ctx, stage)}, {one.id: one.weight for one in data.weights}
    if set(parts) != set(weights):
        raise HTTPException(409, "Las partes del tablero cambiaron. Actualice la página y vuelva a repartir los pesos.")
    if abs(sum(weights.values()) - 100) > 0.001:
        raise HTTPException(422, f"Los pesos deben sumar 100 %: ahora suman {sum(weights.values()):g} %.")
    log(ctx, "tablero_pesos", ctx.audit_id, stage=stage, before={key: part.weight for key, part in parts.items()}, after=weights)
    for key, part in parts.items():
        part.weight = weights[key]
    return board_view(ctx, stage)


# --- Rutas: partes -----------------------------------------------------------------------------
@audits.post("/board/{stage}/parts", status_code=201)
def add_part(stage: Stage, data: PartInput, ctx: Access):
    """La parte nueva entra con peso 0: después se reparten los pesos para que vuelvan a sumar 100 %."""
    require_manager(ctx)
    require_open(ctx, stage)
    check_member(ctx, data.responsible_id)
    check_dates(data.start, data.end)
    part = ctx.add(m.BoardPart, stage=stage, title=data.title, responsible_id=data.responsible_id, start=data.start, end=data.end,
                   first_start=data.start, first_end=data.end,
                   position=next_position(ctx, m.BoardPart, m.BoardPart.stage == stage))
    log(ctx, "tablero_parte_creada", part.id, stage=stage)
    return board_view(ctx, stage)


@audits.put("/board/parts/{part_id}")
def edit_part(part_id: str, data: PartInput, ctx: Access):
    require_manager(ctx)
    part = get_part(ctx, part_id)
    if data.responsible_id != part.responsible_id:
        check_member(ctx, data.responsible_id)
    check_dates(data.start, data.end)
    if (data.start, data.end) != (part.start, part.end):
        if part.start is None:
            part.first_start, part.first_end = data.start, data.end
        elif data.start is None:
            raise HTTPException(422, "Una parte programada no puede quedar sin fechas.")
        elif len(data.reason.strip()) < 5:
            raise HTTPException(422, "Indique el motivo del cambio de fechas.")
        else:
            ctx.add(m.BoardEntry, part_id=part.id, kind="reprogramacion", day=today(), author_id=ctx.user_id,
                    text=f"Del {part.start:%d/%m/%Y} al {part.end:%d/%m/%Y} pasa a: del {data.start:%d/%m/%Y} al {data.end:%d/%m/%Y}. "
                         f"Motivo: {data.reason.strip()}")
    log(ctx, "tablero_parte_modificada", part.id, before={"title": part.title, "responsible_id": part.responsible_id},
        after={"title": data.title, "responsible_id": data.responsible_id})
    part.title, part.responsible_id, part.start, part.end = data.title, data.responsible_id, data.start, data.end
    return board_view(ctx, part.stage)


@audits.post("/board/parts/{part_id}/remove")
def remove_part(part_id: str, ctx: Access):
    require_manager(ctx)
    part = get_part(ctx, part_id)
    if part.started or part.progress:
        raise HTTPException(409, "La parte ya tiene avances registrados. Para dejar de contarla, asígnele peso 0.")
    part.archived = True
    log(ctx, "tablero_parte_retirada", part.id, title=part.title)
    return board_view(ctx, part.stage)


@audits.get("/board/parts/{part_id}/entries")
def entries(part_id: str, ctx: Access):
    part = ctx.get(m.BoardPart, part_id)
    rows = list(ctx.db.scalars(ctx.query(m.BoardEntry).where(m.BoardEntry.part_id == part.id).order_by(
        m.BoardEntry.day.desc(), m.BoardEntry.created.desc())))
    names = names_of(ctx, {entry.author_id for entry in rows} | {entry.resolved_by for entry in rows})
    return [entry_view(entry, names) for entry in rows]


@audits.post("/board/parts/{part_id}/entries", status_code=201)
def report(part_id: str, data: EntryInput, ctx: Access):
    """Registro diario. El porcentaje lo pone el responsable; quien tiene tareas en la parte registra solo sus actividades."""
    part, day = get_part(ctx, part_id), data.day or today()
    responsible = part.responsible_id == ctx.user_id
    if not responsible and ctx.db.scalar(select(m.BoardTask.id).where(
            m.BoardTask.audit_id == ctx.audit_id, m.BoardTask.part_id == part.id, m.BoardTask.assignee_id == ctx.user_id,
            ~m.BoardTask.archived).limit(1)) is None:
        raise HTTPException(403, "Registran avances el responsable de la parte y quienes tienen tareas en ella.")
    if part.validated_at:
        raise HTTPException(409, "La parte ya tiene conformidad. Si falta algo, la jefatura puede devolverla con observaciones.")
    if responsible and data.progress is None:
        raise HTTPException(422, "Indique el porcentaje de avance de la parte.")
    if not responsible and data.progress is not None:
        raise HTTPException(403, "El porcentaje de avance lo registra solo el responsable de la parte.")
    if day > today():
        raise HTTPException(422, "La fecha del registro no puede ser futura.")
    entry = ctx.add(m.BoardEntry, part_id=part.id, kind="avance", day=day, progress=data.progress, text=data.text,
                    limitation=data.limitation.strip(), author_id=ctx.user_id)
    part.started = True
    if responsible:  # un registro atrasado no reemplaza el avance de un día posterior
        part.progress = ctx.db.scalar(select(m.BoardEntry.progress).where(
            m.BoardEntry.audit_id == ctx.audit_id, m.BoardEntry.part_id == part.id, m.BoardEntry.progress.is_not(None)
        ).order_by(m.BoardEntry.day.desc(), m.BoardEntry.created.desc()).limit(1))
        if part.progress >= 100:
            part.observed = False
    log(ctx, "tablero_avance", entry.id, part=part.id, progress=data.progress)
    return board_view(ctx, part.stage)


@audits.post("/board/parts/{part_id}/validate")
def validate(part_id: str, ctx: Access):
    ctx.require_chief()
    part = get_part(ctx, part_id)
    if status(part) != "en_revision":
        raise HTTPException(409, "La conformidad se da cuando el responsable registró el 100 %.")
    part.validated_by, part.validated_at = ctx.user_id, m.now()
    ctx.add(m.BoardEntry, part_id=part.id, kind="conformidad", day=today(), author_id=ctx.user_id, text="Conformidad de la jefatura.")
    log(ctx, "tablero_conformidad", part.id)
    return board_view(ctx, part.stage)


@audits.post("/board/parts/{part_id}/observe")
def observe(part_id: str, data: ObserveInput, ctx: Access):
    """Devuelve una parte terminada o en revisión, con lo que falta y el avance en que queda."""
    ctx.require_chief()
    part = get_part(ctx, part_id)
    if part.progress < 100:
        raise HTTPException(409, "Solo se observa una parte registrada al 100 %. Antes de eso, use la revisión de pares.")
    part.validated_by = part.validated_at = None
    part.observed, part.progress = True, data.progress
    ctx.add(m.BoardEntry, part_id=part.id, kind="observacion", day=today(), author_id=ctx.user_id, progress=data.progress, text=data.text)
    log(ctx, "tablero_observada", part.id, progress=data.progress)
    return board_view(ctx, part.stage)


@audits.post("/board/parts/{part_id}/comments", status_code=201)
def comment(part_id: str, data: TextInput, ctx: Access):
    """Revisión de pares: cualquier persona de la comisión deja su comentario."""
    part = get_part(ctx, part_id)
    entry = ctx.add(m.BoardEntry, part_id=part.id, kind="comentario", day=today(), author_id=ctx.user_id, text=data.text)
    log(ctx, "tablero_comentario", entry.id, part=part.id)
    return board_view(ctx, part.stage)


@audits.post("/board/entries/{entry_id}/resolve")
def resolve(entry_id: str, data: TextInput, ctx: Access):
    """Decisión sobre una limitación (jefatura) o atención de un comentario de pares (responsable o jefatura)."""
    entry = ctx.get(m.BoardEntry, entry_id)
    part = get_part(ctx, entry.part_id)
    ctx.db.refresh(entry)  # pudo atenderse mientras se esperaba el bloqueo de la parte
    if entry.kind == "comentario":
        if part.responsible_id != ctx.user_id and not ctx.can_correct:
            raise HTTPException(403, "El comentario lo atiende el responsable de la parte o la jefatura.")
    elif entry.limitation:
        ctx.require_chief()
    else:
        raise HTTPException(409, "Este registro no tiene una limitación por atender.")
    if entry.resolved_at:
        raise HTTPException(409, "Ya fue atendido.")
    entry.resolution, entry.resolved_by, entry.resolved_at = data.text, ctx.user_id, m.now()
    log(ctx, "tablero_atendido", entry.id, kind=entry.kind)
    return board_view(ctx, part.stage)


# --- Rutas: tareas por persona -----------------------------------------------------------------
@audits.post("/board/parts/{part_id}/tasks", status_code=201)
def add_task(part_id: str, data: TaskInput, ctx: Access):
    part = get_part(ctx, part_id)
    require_organizer(ctx, part)
    check_member(ctx, data.assignee_id)
    check_dates(data.start, data.end)
    task = ctx.add(m.BoardTask, part_id=part.id, title=data.title, assignee_id=data.assignee_id, start=data.start, end=data.end,
                   position=next_position(ctx, m.BoardTask, m.BoardTask.part_id == part.id))
    log(ctx, "tablero_tarea_creada", task.id, part=part.id)
    return board_view(ctx, part.stage)


@audits.put("/board/tasks/{task_id}")
def edit_task(task_id: str, data: TaskInput, ctx: Access):
    task, part = get_task(ctx, task_id)
    require_organizer(ctx, part)
    if data.assignee_id != task.assignee_id:
        check_member(ctx, data.assignee_id)
    check_dates(data.start, data.end)
    log(ctx, "tablero_tarea_modificada", task.id, before={"title": task.title, "assignee_id": task.assignee_id,
                                                          "start": str(task.start), "end": str(task.end)})
    task.title, task.assignee_id, task.start, task.end = data.title, data.assignee_id, data.start, data.end
    return board_view(ctx, part.stage)


@audits.post("/board/tasks/{task_id}/done")
def complete_task(task_id: str, data: DoneInput, ctx: Access):
    task, part = get_task(ctx, task_id)
    if task.assignee_id != ctx.user_id:
        require_organizer(ctx, part)
    task.done_on, task.done_by = (today(), ctx.user_id) if data.done else (None, None)
    log(ctx, "tablero_tarea_cumplida" if data.done else "tablero_tarea_reabierta", task.id)
    return board_view(ctx, part.stage)


@audits.post("/board/tasks/{task_id}/remove")
def remove_task(task_id: str, ctx: Access):
    task, part = get_task(ctx, task_id)
    require_organizer(ctx, part)
    task.archived = True
    log(ctx, "tablero_tarea_retirada", task.id, title=task.title)
    return board_view(ctx, part.stage)
