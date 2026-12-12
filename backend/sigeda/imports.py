"""Importación histórica: staging fiel al Excel, conciliación y promoción a entidades relacionales.

Reglas (ver docs/BUSINESS_RULES.md):
- Cada fila se conserva literal en `import_rows.values`.
- `issues` son incidencias bloqueantes: la fila no se promueve. `warnings` no bloquean, pero se
  reportan y nunca se corrigen en silencio.
- Los códigos históricos (PKG, D, REQ, REL, PRC) se registran en `legacy_codes`; una reimportación
  solo incorpora códigos nuevos.
- No se crean padres ficticios ni numerales inventados. Los estados históricos se conservan como
  importados, nunca como evaluaciones verificadas.
"""

from collections import Counter, defaultdict
from datetime import date, datetime
import hashlib
from io import BytesIO
import mimetypes
import re
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import File, HTTPException, UploadFile
from openpyxl import load_workbook
from sqlalchemy import func
from zipfile import BadZipFile, ZipFile

from . import models as m, papers
from .extraction import MAX_ARCHIVE_TOTAL, archive_name
from .documents import spreadsheet
from .schemas import ImportProposal
from .storage import lock_key
from .workflow import Access, apply_due, audits, listing, log, row

LIMA = ZoneInfo("America/Lima")
HEADERS = {
    "PAQUETES": "ID_PAQUETE ID_PROCESAMIENTO FECHA_HORA_INGRESO TIPO_PAQUETE NOMBRE_ORIGINAL_PAQUETE RUTA_ENTRADA HASH_PAQUETE NUMERO_ELEMENTOS_DETECTADOS NUMERO_DOCUMENTOS_PROCESADOS NUMERO_ELEMENTOS_REVISAR ESTADO OBSERVACION",
    "DOCUMENTOS": "ID_DOCUMENTO ID_PAQUETE ID_PROCESAMIENTO FECHA_HORA_INGRESO GRUPO_DOCUMENTAL TIPO_DOCUMENTO FECHA_DOCUMENTO NUMERO_DOCUMENTO EMISOR ID_DOCUMENTO_PADRE NOMBRE_ORIGINAL RUTA_ORIGINAL RUTA_INTERNA_ORIGINAL NOMBRE_ORGANIZADO RUTA_ORGANIZADA DESCRIPCION_BREVE HASH_SHA256 TAMANO EXTENSION ESTADO DUPLICADO_DE OBSERVACION",
    "REQUERIMIENTOS": "ID_REQUERIMIENTO ID_DOCUMENTO_REQUERIMIENTO NUMERO_OFICIO FECHA_OFICIO PUNTO TEXTO_SOLICITADO DESCRIPCION_BREVE ESTADO_ATENCION OBSERVACION",
    "RELACIONES": "ID_RELACION ID_DOCUMENTO ID_REQUERIMIENTO PUNTO TIPO_RELACION JUSTIFICACION_BREVE CONFIANZA ESTADO_VALIDACION",
    "PROCESAMIENTOS": "ID_PROCESAMIENTO FECHA_HORA_INICIO FECHA_HORA_FIN TIPO PROCESAMIENTO_ORIGEN VERSION_REGLAS NUMERO_PAQUETES NUMERO_DOCUMENTOS NUMERO_PROCESADOS NUMERO_REVISAR ESTADO UBICACION_RESPALDO RESUMEN",
}
PRIMARY = {sheet: names.split()[0] for sheet, names in HEADERS.items()}
# Referencias cuya ausencia impide promover la fila (la relación carece de sentido sin ellas).
REQUIRED_FKS = {"RELACIONES": {"ID_DOCUMENTO": "DOCUMENTOS", "ID_REQUERIMIENTO": "REQUERIMIENTOS"}}
# Referencias opcionales: su ausencia se reporta y la fila se promueve sin el vínculo.
OPTIONAL_FKS = {
    "PAQUETES": {"ID_PROCESAMIENTO": "PROCESAMIENTOS"},
    "DOCUMENTOS": {"ID_PAQUETE": "PAQUETES", "ID_PROCESAMIENTO": "PROCESAMIENTOS",
                   "ID_DOCUMENTO_PADRE": "DOCUMENTOS", "DUPLICADO_DE": "DOCUMENTOS"},
    "REQUERIMIENTOS": {"ID_DOCUMENTO_REQUERIMIENTO": "DOCUMENTOS"},
    "PROCESAMIENTOS": {"PROCESAMIENTO_ORIGEN": "PROCESAMIENTOS"},
}
UNCLASSIFIED = {"REQSIN", "REQMULTI"}
RELATION_ALIASES = {"NO-DETERMINADA": "NO_DETERMINADA"}
LETTERS = dict(zip("BCDEFGHIJKLMN", [
    "oficio_enviado", "codigo_emitido", "emision_emitido", "entidad", "asunto_emitido", "comentario_emitido",
    "notificacion", "codigo_recibido", "documento_recibido", "emision_recibido", "asunto_recibido",
    "comentario_recibido", "medio",
], strict=True))
EMITTED_COLUMNS, RECEIVED_COLUMNS = "BCDEFGH", "IJKL"
DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y", "%d.%m.%Y",
                "%d-%m-%Y", "%d/%m/%Y %H:%M:%S", "%d.%m.%Y %H:%M")
SHA = re.compile(r"[a-fA-F0-9]{64}")
DATE_IN_TEXT = r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})"


# --- Normalización ---------------------------------------------------------------------------
def literal(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def text(value, limit=None):
    if blank(value):
        return None
    result = str(value).strip()
    if isinstance(value, float) and value.is_integer():
        result = str(int(value))
    return result[:limit] if limit else result


def datetime_value(value):
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str) and value.strip():
        for template in DATE_FORMATS:
            try:
                return datetime.strptime(value.strip(), template)
            except ValueError:
                continue
    return None


def date_value(value):
    moment = datetime_value(value)
    return moment.date().isoformat() if moment else None


def as_date(value):
    return date.fromisoformat(value) if value else None


def aware(value):
    moment = datetime_value(value)
    return moment.replace(tzinfo=LIMA) if moment and moment.tzinfo is None else moment


def number(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def number_core(value):
    """Núcleo comparable de un número de oficio: '001-2026' a partir de 'Oficio N° 001-2026-CG/...'."""
    match = re.search(r"(\d{1,7})\s*-\s*(\d{4})", value or "")
    return f"{int(match.group(1))}-{match.group(2)}" if match else None


def allowed_sheet(sheet):
    if sheet.max_row > 15000 or sheet.max_column > 100:
        raise HTTPException(422, f"La hoja {sheet.title} supera los límites de importación.")


# --- Índice documental maestro ------------------------------------------------------------------
def inspect_index(book):
    index_rows, unknown = [], {}
    for name, expected in HEADERS.items():
        if name not in book:
            raise HTTPException(422, f"Falta la hoja obligatoria {name}.")
        sheet = book[name]
        allowed_sheet(sheet)
        headers = [str(cell.value).strip() if cell.value is not None else "" for cell in sheet[1]]
        missing = set(expected.split()) - set(headers)
        if missing or len(set(filter(None, headers))) != len(list(filter(None, headers))):
            raise HTTPException(422, f"Revise las cabeceras de {name}. Faltantes: {', '.join(sorted(missing)) or 'ninguna'}.")
        extra = [header for header in headers if header and header not in expected.split()]
        if extra:
            unknown[name] = extra
        for cells in sheet.iter_rows(min_row=2):
            if all(blank(cell.value) for cell in cells):
                continue
            fields = {header or cell.column_letter: literal(cell.value) for header, cell in zip(headers, cells)}
            index_rows.append({"sheet": name, "row": cells[0].row, "values": fields, "issues": [], "warnings": [],
                               "proposed": {}})

    keys, points, hashes = Counter(), set(), Counter()
    for entry in index_rows:
        name, values = entry["sheet"], entry["values"]
        code = text(values.get(PRIMARY[name]))
        point = text(values.get("PUNTO")) if name == "REQUERIMIENTOS" else None
        keys[(name, code, point)] += 1
        if name == "REQUERIMIENTOS":
            points.add((code, point))
        if name == "DOCUMENTOS" and SHA.fullmatch(text(values.get("HASH_SHA256")) or ""):
            hashes[text(values["HASH_SHA256"]).lower()] += 1
    present = {(name, code) for name, code, _ in keys}

    for entry in index_rows:
        name, values, issues, warnings = entry["sheet"], entry["values"], entry["issues"], entry["warnings"]
        code = text(values.get(PRIMARY[name]))
        point = text(values.get("PUNTO"))
        if not code:
            issues.append("Identificador histórico ausente.")
        elif keys[(name, code, point if name == "REQUERIMIENTOS" else None)] > 1:
            issues.append("Clave histórica duplicada.")
        if name == "REQUERIMIENTOS" and not point:
            issues.append("Numeral (PUNTO) ausente: la clave del requerimiento incluye el numeral.")
        for column, target in REQUIRED_FKS.get(name, {}).items():
            value = text(values.get(column))
            if value is None or value in UNCLASSIFIED:
                continue
            if (target, value) not in present:
                issues.append(f"{column}: referencia huérfana ({value}).")
        for column, target in OPTIONAL_FKS.get(name, {}).items():
            value = text(values.get(column))
            if value and value not in UNCLASSIFIED and (target, value) not in present:
                warnings.append(f"{column}: referencia huérfana ({value}). Se incorpora sin ese vínculo.")
        if name == "RELACIONES":
            requirement = text(values.get("ID_REQUERIMIENTO"))
            if requirement is None or requirement in UNCLASSIFIED:
                entry["proposed"]["alcance"] = "pendiente_clasificacion"
                warnings.append("Requerimiento no identificado: queda pendiente de clasificación, sin relación.")
            elif not point:
                entry["proposed"]["alcance"] = "oficio"
            elif (requirement, point) not in points:
                issues.append("El numeral asociado no existe para este requerimiento.")
            else:
                entry["proposed"]["alcance"] = "numeral"
            raw = text(values.get("TIPO_RELACION"))
            canonical = RELATION_ALIASES.get(raw, raw)
            if raw and canonical not in m.RELATION_TYPES:
                warnings.append(f"TIPO_RELACION desconocido ({raw}); se conserva el valor original.")
            elif raw != canonical:
                warnings.append(f"TIPO_RELACION {raw} se mapea explícitamente a {canonical}.")
            entry["proposed"]["tipo_relacion"] = canonical if canonical in m.RELATION_TYPES else None
        if name == "DOCUMENTOS":
            digest = text(values.get("HASH_SHA256"))
            if not digest or not SHA.fullmatch(digest):
                warnings.append("SHA-256 ausente o inválido: no se podrá declarar duplicado exacto.")
            elif hashes[digest.lower()] > 1:
                entry["proposed"]["bytes_compartidos"] = hashes[digest.lower()]
            if text(values.get("GRUPO_DOCUMENTAL")) and values["GRUPO_DOCUMENTAL"] not in m.GROUPS:
                warnings.append("Grupo documental no reconocido. Requiere conciliación.")
            if not text(values.get("RUTA_ORIGINAL")) and not text(values.get("RUTA_ORGANIZADA")):
                warnings.append("Ruta documental no informada.")
        if name == "PAQUETES":
            digest = text(values.get("HASH_PAQUETE"))
            if digest and not SHA.fullmatch(digest):
                warnings.append("HASH_PAQUETE con formato inválido.")
        for key, value in values.items():
            if key.startswith("FECHA") and not blank(value) and not date_value(value):
                warnings.append(f"{key}: fecha no reconocida ({str(value)[:40]}). Se conserva el valor original.")
    if unknown:
        for entry in index_rows[:1]:
            entry["warnings"].append("Columnas no previstas: " + "; ".join(
                f"{sheet}: {', '.join(columns)}" for sheet, columns in unknown.items()))
    return index_rows


# --- Matriz de correspondencia ------------------------------------------------------------------
CHANNEL_RULES = (
    (r"casilla", "Casilla Electrónica - CGR"),  # medio oficial de notificación de la CGR
    (r"whats\s*app", "WhatsApp"), (r"drive", "Enlace de Google Drive"),
    (r"mesa de partes virtual", "Mesa de partes virtual"), (r"mesa de partes presencial|presencial", "Mesa de partes presencial"),
    (r"\bsgd\b", "SGD virtual"), (r"correo|e-?mail", "Correo electrónico"),
)
REQUEST_SUBJECT = re.compile(r"requerimiento|reiterativ|solicitud de (informaci|documenta)", re.I)
EXTENSION_SUBJECT = re.compile(r"ampliaci[oó]n", re.I)
SGD_PATTERNS = (
    re.compile(r"\bSGD[ -]?(?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]*\b", re.I),
    re.compile(r"\b(?:Prove[ií]do|Expediente|Registro|Hoja de ruta|HR)\s*(?:N[°ºo.]*\s*)?\d[\w/-]*", re.I),
)


def channel(medium):
    for pattern, label in CHANNEL_RULES:
        if re.search(pattern, medium or "", re.I):
            return label
    return "Otros medios" if medium else ""


def reception_date(*texts):
    for value in texts:
        match = re.search(r"(?:correo|recib\w*|recepci[oó]n|ingres\w*|remitid\w*)\D{0,25}" + DATE_IN_TEXT, value or "", re.I)
        if match:
            return date_value(match.group(1).replace("-", "/"))
    return None


def sgd_codes(*texts):
    found = []
    for value in texts:
        for pattern in SGD_PATTERNS:
            found.extend(match.group(0).strip()[:80] for match in pattern.finditer(value or ""))
    return list(dict.fromkeys(found))[:20]


def inspect_correspondence(book):
    if "EP-MC" not in book:
        raise HTTPException(422, "No se encontró la hoja EP-MC.")
    sheet = book["EP-MC"]
    allowed_sheet(sheet)
    if sheet.max_column < 14 or sheet.max_row < 3:
        raise HTTPException(422, "La hoja EP-MC no contiene las columnas B:N y las cabeceras esperadas.")
    merged, starts = {}, {}
    for region in sheet.merged_cells.ranges:
        if region.min_row < 4 or region.min_col != region.max_col or not 2 <= region.min_col <= 8:
            continue
        for index in range(region.min_row + 1, region.max_row + 1):
            merged[(index, region.min_col)] = sheet.cell(region.min_row, region.min_col).value
            starts[(index, region.min_col)] = region.min_row
    records, emitted_codes, received_codes = [], Counter(), Counter()
    emitted_rows = {}
    for index in range(4, sheet.max_row + 1):
        cells = {column: sheet[f"{column}{index}"].value for column in LETTERS}
        if all(blank(value) for value in cells.values()):
            continue
        data = {key: cells[column] if not blank(cells[column]) else merged.get((index, offset))
                for offset, (column, key) in enumerate(LETTERS.items(), 2)}
        issues, warnings, proposed = [], [], {}
        for key in ("emision_emitido", "emision_recibido", "notificacion"):
            proposed[key] = date_value(data[key])
            if not blank(data[key]) and not proposed[key]:
                warnings.append(f"{key}: fecha no reconocida ({str(data[key])[:30]}). Se conserva el texto original.")
        own_emitted = any(not blank(cells[column]) for column in EMITTED_COLUMNS)
        anchor = index if own_emitted else starts.get((index, 2)) or starts.get((index, 3))
        proposed["emitido"] = own_emitted
        proposed["fila_oficio"] = anchor
        if own_emitted:
            code = text(data["codigo_emitido"])
            if code:
                emitted_codes[code] += 1
                if emitted_codes[code] > 1:
                    issues.append(f"Código emitido {code} repetido en filas independientes.")
            if not text(data["asunto_emitido"]):
                issues.append("Comunicación emitida sin asunto.")
            emitted_rows[index] = data
            subject = text(data["asunto_emitido"]) or ""
            proposed["requerimiento"] = bool(REQUEST_SUBJECT.search(subject))
            if proposed["emision_emitido"] and proposed["notificacion"] and proposed["emision_emitido"] > proposed["notificacion"]:
                warnings.append("Fechas incompatibles: la emisión es posterior a la notificación. Verifique el año.")
        received = any(not blank(cells[column]) for column in RECEIVED_COLUMNS)
        proposed["recibido"] = received
        if received:
            incoming = text(data["codigo_recibido"])
            if incoming:
                received_codes[incoming] += 1
                if received_codes[incoming] > 1:
                    issues.append(f"Código recibido {incoming} repetido. Requiere conciliación.")
            if not text(data["asunto_recibido"]) and not text(data["documento_recibido"]):
                issues.append("Comunicación recibida sin documento ni asunto.")
            medium = text(data["medio"]) or ""
            comment = text(data["comentario_recibido"]) or ""
            proposed["medio_original"] = medium
            proposed["medio"] = channel(medium)[:60]
            proposed["recepcion"] = reception_date(medium, comment)
            proposed["sgd"] = sgd_codes(medium, comment)
            proposed["enlaces"] = re.findall(r"https?://[^\s<>]+", f"{medium} {comment}")
            if anchor is None:
                proposed["vinculo"] = None
                warnings.append("Recepción sin oficio emitido identificable en la fila: se registrará sin vínculo.")
            else:
                origin = emitted_rows.get(anchor, {})
                text_ = f"{text(data['asunto_recibido']) or ''} {comment}"
                if EXTENSION_SUBJECT.search(text_):
                    proposed["vinculo"] = "solicita_ampliacion"
                elif REQUEST_SUBJECT.search(text(origin.get("asunto_emitido")) or ""):
                    proposed["vinculo"] = "responde"
                else:
                    proposed["vinculo"] = "referencia"
                emitted_date = date_value(origin.get("emision_emitido"))
                if proposed["vinculo"] == "responde" and emitted_date and proposed["emision_recibido"] \
                        and proposed["emision_recibido"] < emitted_date:
                    warnings.append("La respuesta tiene fecha anterior al oficio vinculado. Verifique la relación.")
        elif not blank(cells["M"]) or not blank(cells["N"]):
            warnings.append("Comentario o medio de recepción sin documento recibido: se conserva solo en staging.")
        proposed["contexto"] = {key: literal(value) for key, value in data.items()}
        records.append({"sheet": "EP-MC", "row": index, "values": {column: literal(value) for column, value in cells.items()},
                        "proposed": proposed, "issues": issues, "warnings": warnings})
    return records


# --- Endpoints ------------------------------------------------------------------------------
@audits.get("/imports")
def batches(ctx: Access):
    return listing(ctx, m.ImportBatch, order=m.ImportBatch.created.desc())


@audits.post("/imports/{kind}", status_code=201)
def preview(kind: str, ctx: Access, file: Annotated[UploadFile, File()]):
    if kind not in ("indice", "correspondencia"):
        raise HTTPException(404, "Formato de importación desconocido.")
    payload = file.file.read(12 * 1024 * 1024 + 1)
    if len(payload) > 12 * 1024 * 1024:
        raise HTTPException(413, "El Excel supera el límite de 12 MB.")
    digest = hashlib.sha256(payload).hexdigest()
    lock_key(ctx.db, f"import:{ctx.audit_id}:{kind}:{digest}")
    existing = ctx.db.scalar(ctx.query(m.ImportBatch).where(m.ImportBatch.kind == kind, m.ImportBatch.sha256 == digest))
    if existing:
        return {**row(existing), "reused": True}
    try:
        with ZipFile(BytesIO(payload)) as archive:
            entries = archive.infolist()
            if len(entries) > 1000 or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_TOTAL:
                raise ValueError
            for entry in entries:
                archive_name(entry)
        book = load_workbook(BytesIO(payload), data_only=False, keep_links=False)
    except (BadZipFile, ValueError, OSError, KeyError):
        raise HTTPException(422, "No fue posible leer el Excel como un archivo XLSX válido y dentro de los límites.") from None
    try:
        rows = inspect_index(book) if kind == "indice" else inspect_correspondence(book)
    finally:
        book.close()
    counts = dict(Counter(record["sheet"] for record in rows))
    counts.update(incidencias=sum(bool(record["issues"]) for record in rows),
                  advertencias=sum(bool(record["warnings"]) for record in rows), filas=len(rows), confirmado=False)
    batch = ctx.add(m.ImportBatch, kind=kind, sha256=digest, filename=(file.filename or "importacion.xlsx")[:250],
                    counts=counts)
    ctx.db.add_all(m.ImportRow(audit_id=ctx.audit_id, batch_id=batch.id, **record) for record in rows)
    log(ctx, "excel_previsualizado", batch.id, kind=kind)
    return row(batch)


@audits.get("/imports/{batch_id}")
def import_detail(batch_id: str, ctx: Access, offset: int = 0, only: str | None = None):
    batch = ctx.get(m.ImportBatch, batch_id)
    query = ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id)
    if only == "incidencias":
        query = query.where(func.jsonb_array_length(m.ImportRow.issues) > 0)
    elif only == "advertencias":
        query = query.where(func.jsonb_array_length(m.ImportRow.warnings) > 0)
    total = ctx.db.scalar(query.with_only_columns(func.count()).order_by(None))
    records = ctx.db.scalars(query.order_by(m.ImportRow.sheet, m.ImportRow.row).offset(max(offset, 0)).limit(100))
    return {**row(batch), "total": total, "rows": [row(record) for record in records]}


@audits.put("/imports/{batch_id}/rows/{row_id}")
def revise_proposal(batch_id: str, row_id: str, data: ImportProposal, ctx: Access):
    batch = ctx.db.scalar(ctx.query(m.ImportBatch).where(m.ImportBatch.id == batch_id).with_for_update())
    if batch is None:
        raise HTTPException(404, "Importación no disponible.")
    entry = ctx.get(m.ImportRow, row_id)
    if entry.batch_id != batch_id or batch.kind != "correspondencia":
        raise HTTPException(404, "La fila de correspondencia no está disponible.")
    if batch.counts["confirmado"]:
        raise HTTPException(409, "La importación ya fue confirmada.")
    proposed = dict(entry.proposed)
    if proposed.get("recibido"):
        proposed.update(recepcion=data.received.isoformat() if data.received else None, medio=data.channel,
                        sgd=data.sgd_codes)
        if proposed.get("fila_oficio") is not None and data.link_kind:
            proposed["vinculo"] = data.link_kind
    if proposed.get("emitido") and data.requerimiento is not None:
        proposed["requerimiento"] = data.requerimiento
    entry.proposed = proposed
    log(ctx, "propuesta_de_importacion_editada", entry.id)
    return row(entry)


@audits.post("/imports/{batch_id}/confirm")
def confirm(batch_id: str, ctx: Access):
    batch = ctx.db.scalar(ctx.query(m.ImportBatch).where(m.ImportBatch.id == batch_id).with_for_update())
    if batch is None:
        raise HTTPException(404, "Importación no disponible.")
    if batch.counts["confirmado"]:
        return row(batch)
    lock_key(ctx.db, f"promotion:{ctx.audit_id}")
    summary = promote_correspondence(ctx, batch) if batch.kind == "correspondencia" else promote_index(ctx, batch)
    ctx.db.flush()
    records = list(ctx.db.scalars(ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id)))
    batch.counts = {**batch.counts, "confirmado": True, "incidencias": sum(bool(r.issues) for r in records),
                    "advertencias": sum(bool(r.warnings) for r in records), **summary}
    log(ctx, "excel_confirmado", batch.id, **summary)
    return row(batch)


def warn(record, message):
    record.warnings = [*record.warnings, message]


# --- Promoción de la matriz de correspondencia ---------------------------------------------------
def find_letter(ctx, direction, code, number, issued, subject):
    query = ctx.query(m.Correspondence).where(m.Correspondence.direction == direction, m.Correspondence.annulled.is_(False))
    parsed = papers.parse(code, direction)
    if parsed:
        found = ctx.db.scalar(query.where(m.Correspondence.part == parsed[0], m.Correspondence.seq == parsed[1]))
        if found is not None and (found.legacy_paper_code == code or found.number == number):
            return found
    if code:
        found = ctx.db.scalar(query.where(m.Correspondence.legacy_paper_code == code))
        if found is not None:
            return found
    return ctx.db.scalar(query.where(m.Correspondence.number.is_not_distinct_from(number),
                                     m.Correspondence.issued.is_not_distinct_from(issued),
                                     m.Correspondence.subject == subject).limit(1))


def place(ctx, record, letter, code, counts, targets=()):
    """Asigna el código C: respeta el histórico (C1.n → C1.1.n) si está libre; si no, el siguiente de la parte."""
    parsed = papers.parse(code, letter.direction)
    part = parsed[0] if parsed else papers.part_for(ctx, letter.direction, targets)
    papers.assign(ctx, letter, part, parsed[1] if parsed else None)
    if parsed and letter.seq != parsed[1]:
        warn(record, f"El código {code} ya estaba ocupado: se asignó {letter.paper_code}.")
        counts["codigos_reasignados"] += 1
    elif code and not parsed:
        warn(record, f"El código {code} no sigue el formato C1/C2: se asignó {letter.paper_code}.")
        counts["codigos_reasignados"] += 1
    elif parsed and code != letter.paper_code:
        counts["codigos_normalizados"] += 1


def promote_correspondence(ctx, batch):
    counts = Counter()
    anchors = {}
    records = ctx.db.scalars(ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id).order_by(m.ImportRow.row))
    for record in records:
        proposed, fields = record.proposed, record.proposed["contexto"]
        if record.issues:
            counts["filas_omitidas"] += 1
            continue
        if proposed.get("emitido"):
            code = text(fields["codigo_emitido"], 80)
            values = dict(number=text(fields["oficio_enviado"], 120), issued=as_date(proposed["emision_emitido"]),
                          subject=text(fields["asunto_emitido"], 350))
            letter = find_letter(ctx, "emitida", code, **values)
            if letter is not None:
                counts["emitidas_existentes"] += 1
            else:
                letter = ctx.add(m.Correspondence, direction="emitida", kind="Documento importado", legacy_paper_code=code,
                                 entity=text(fields["entidad"], 250) or "", comment=text(fields["comentario_emitido"]) or "",
                                 created_by=ctx.user_id, **values)
                place(ctx, record, letter, code, counts)
                counts["comunicaciones_creadas"] += 1
                if proposed.get("requerimiento"):
                    request = ctx.add(m.Request, letter_id=letter.id, business_days=5)
                    counts["requerimientos_creados"] += 1
                    notified = as_date(proposed.get("notificacion"))
                    if notified and (not letter.issued or notified >= letter.issued):
                        ctx.add(m.Notification, request_id=request.id, effective=notified,
                                channel="Registrado en matriz", reference=f"EP-MC fila {record.row}")
                        apply_due(ctx, request, notified)
                    elif notified:
                        warn(record, "La notificación es anterior a la emisión: no se calculó el plazo.")
            anchors[record.row] = letter.id
        if proposed.get("recibido"):
            code = text(fields["codigo_recibido"], 80)
            subject = text(fields["asunto_recibido"], 350) or text(fields["documento_recibido"], 350)
            values = dict(number=text(fields["documento_recibido"], 120), issued=as_date(proposed["emision_recibido"]),
                          subject=subject)
            letter = find_letter(ctx, "recibida", code, **values)
            if letter is not None:
                counts["recibidas_existentes"] += 1
            else:
                letter = ctx.add(m.Correspondence, direction="recibida", kind="Documento importado", legacy_paper_code=code,
                                 entity=text(fields["entidad"], 250) or "", comment=text(fields["comentario_recibido"]) or "",
                                 reference=text(proposed.get("medio_original"), 250), created_by=ctx.user_id, **values)
                target = anchors.get(proposed.get("fila_oficio"))
                place(ctx, record, letter, code, counts, [target] if target else [])
                counts["comunicaciones_creadas"] += 1
                if any((proposed.get("recepcion"), proposed.get("medio"), proposed.get("sgd"))):
                    ctx.add(m.Receipt, letter_id=letter.id, channel=(proposed.get("medio") or "Sin canal")[:60],
                            received=as_date(proposed.get("recepcion")), sgd_codes=proposed.get("sgd") or [])
                    counts["recepciones_creadas"] += 1
            target = anchors.get(proposed.get("fila_oficio"))
            kind = proposed.get("vinculo")
            if target and kind and not ctx.db.scalar(ctx.query(m.CorrespondenceLink).where(
                m.CorrespondenceLink.source_id == letter.id, m.CorrespondenceLink.target_id == target,
                m.CorrespondenceLink.kind == kind,
            )):
                ctx.add(m.CorrespondenceLink, source_id=letter.id, target_id=target, kind=kind)
                counts["vinculos_creados"] += 1
    return dict(counts)


# --- Promoción del índice documental ---------------------------------------------------------------
class Legacy:
    def __init__(self, ctx, batch):
        self.ctx, self.batch = ctx, batch
        self.codes = {(entry.kind, entry.code): entry.entity_id for entry in ctx.db.scalars(ctx.query(m.LegacyCode))}

    def get(self, kind, code):
        return self.codes.get((kind, code)) if code else None

    def remember(self, kind, code, table, entity_id, record):
        self.codes[(kind, code)] = entity_id
        self.ctx.db.add(m.LegacyCode(id=m.identity(), audit_id=self.ctx.audit_id, kind=kind, code=code[:80],
                                     entity_table=table, entity_id=entity_id, batch_id=self.batch.id, row=record.row))


def promote_index(ctx, batch):
    counts = Counter()
    legacy = Legacy(ctx, batch)
    sheets = defaultdict(list)
    for record in ctx.db.scalars(ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id)
                                 .order_by(m.ImportRow.sheet, m.ImportRow.row)):
        if record.issues:
            counts["filas_omitidas"] += 1
            continue
        sheets[record.sheet].append(record)
    add = lambda model, **fields: ctx.db.add(model(id=fields.pop("id", None) or m.identity(), audit_id=ctx.audit_id, **fields))  # noqa: E731

    for record in sheets["PROCESAMIENTOS"]:
        v = record.values
        code = text(v["ID_PROCESAMIENTO"], 60)
        if legacy.get("PRC", code):
            counts["codigos_existentes"] += 1
            continue
        identifier = m.identity()
        add(m.ProcessingRun, id=identifier, code=code, kind=text(v.get("TIPO"), 60), started=aware(v.get("FECHA_HORA_INICIO")),
            finished=aware(v.get("FECHA_HORA_FIN")), origin_code=text(v.get("PROCESAMIENTO_ORIGEN"), 60),
            rules_version=text(v.get("VERSION_REGLAS"), 250), status=text(v.get("ESTADO"), 40),
            backup_location=text(v.get("UBICACION_RESPALDO")), summary=text(v.get("RESUMEN")),
            counts={key: number(v.get(key)) for key in ("NUMERO_PAQUETES", "NUMERO_DOCUMENTOS", "NUMERO_PROCESADOS", "NUMERO_REVISAR")})
        legacy.remember("PRC", code, "processing_runs", identifier, record)
        counts["procesamientos"] += 1
    ctx.db.flush()

    for record in sheets["PAQUETES"]:
        v = record.values
        code = text(v["ID_PAQUETE"], 80)
        if legacy.get("PKG", code):
            counts["codigos_existentes"] += 1
            continue
        identifier = m.identity()
        digest = text(v.get("HASH_PAQUETE"))
        add(m.Package, id=identifier, code=code, name=text(v.get("NOMBRE_ORIGINAL_PAQUETE")), kind=text(v.get("TIPO_PAQUETE"), 20),
            source_path=text(v.get("RUTA_ENTRADA")), sha256=digest.lower() if digest and SHA.fullmatch(digest) else None,
            legacy_status=text(v.get("ESTADO"), 40), observation=text(v.get("OBSERVACION")),
            run_id=legacy.get("PRC", text(v.get("ID_PROCESAMIENTO"))), created=aware(v.get("FECHA_HORA_INGRESO")) or m.now())
        legacy.remember("PKG", code, "packages", identifier, record)
        counts["paquetes"] += 1
    ctx.db.flush()

    known = {document.sha256: document.id for document in ctx.db.scalars(
        ctx.query(m.Document).where(m.Document.sha256.is_not(None)))}
    paths, parents = set(), []
    for record in sheets["DOCUMENTOS"]:
        v = record.values
        code = text(v["ID_DOCUMENTO"], 80)
        if legacy.get("D", code):
            counts["codigos_existentes"] += 1
            continue
        digest = text(v.get("HASH_SHA256"))
        digest = digest.lower() if digest and SHA.fullmatch(digest) else None
        name = text(v.get("NOMBRE_ORIGINAL"), 250) or code
        document_id = known.get(digest) if digest else None
        if document_id:
            counts["documentos_bytes_compartidos"] += 1
        else:
            document_id = m.identity()
            add(m.Document, id=document_id, name=name, sha256=digest, size=number(v.get("TAMANO")) or 0,
                mime=mimetypes.guess_type(name)[0] or "application/octet-stream",
                group=text(v.get("GRUPO_DOCUMENTAL"), 80) or "00_ENTRADA", code=code, status="historico", origin="historico",
                kind=text(v.get("TIPO_DOCUMENTO"), 160), doc_number=text(v.get("NUMERO_DOCUMENTO"), 250),
                doc_date=as_date(date_value(v.get("FECHA_DOCUMENTO"))), issuer=text(v.get("EMISOR"), 250),
                description=text(v.get("DESCRIPCION_BREVE")), created=aware(v.get("FECHA_HORA_INGRESO")) or m.now())
            if digest:
                known[digest] = document_id
            counts["documentos"] += 1
            if text(v.get("ID_DOCUMENTO_PADRE")):
                parents.append((document_id, text(v["ID_DOCUMENTO_PADRE"]), record))
        package_id = legacy.get("PKG", text(v.get("ID_PAQUETE")))
        path = (text(v.get("RUTA_INTERNA_ORIGINAL")) or text(v.get("RUTA_ORIGINAL")) or name)
        if (package_id, path) in paths:
            path = f"{path} [{code}]"
        paths.add((package_id, path))
        add(m.Occurrence, document_id=document_id, package_id=package_id, path=path, legacy_code=code,
            organized_path=text(v.get("RUTA_ORGANIZADA")), legacy_status=text(v.get("ESTADO"), 40),
            observation=text(v.get("OBSERVACION")))
        legacy.remember("D", code, "documents", document_id, record)
        counts["ocurrencias"] += 1
    ctx.db.flush()
    for document_id, parent_code, record in parents:
        parent_id = legacy.get("D", parent_code)
        if parent_id and parent_id != document_id:
            ctx.db.get(m.Document, document_id).parent_id = parent_id
        elif not parent_id:
            warn(record, f"Documento padre {parent_code} no incorporado; el vínculo queda pendiente.")
    ctx.db.flush()

    audit = ctx.db.get(m.Audit, ctx.audit_id)
    requests_by_code = defaultdict(list)
    for record in sheets["REQUERIMIENTOS"]:
        requests_by_code[text(record.values["ID_REQUERIMIENTO"], 80)].append(record)
    items = {}
    for code, records in requests_by_code.items():
        request_id = legacy.get("REQ", code)
        if request_id is None:
            first = records[0].values
            request_id = attach_request(ctx, code, text(first.get("NUMERO_OFICIO"), 120),
                                        as_date(date_value(first.get("FECHA_OFICIO"))), audit, records[0], counts)
            legacy.remember("REQ", code, "requests", request_id, records[0])
            source = legacy.get("D", text(first.get("ID_DOCUMENTO_REQUERIMIENTO")))
            if source:
                letter_id = ctx.db.get(m.Request, request_id).letter_id
                for occurrence in ctx.db.scalars(ctx.query(m.Occurrence).where(
                    m.Occurrence.document_id == source, m.Occurrence.letter_id.is_(None),
                )):
                    occurrence.letter_id = letter_id
        existing = {item.numeral: item.id for item in ctx.db.scalars(ctx.query(m.Item).where(m.Item.request_id == request_id))}
        position = len(existing)
        for record in records:
            v = record.values
            numeral = text(v.get("PUNTO"), 40)
            if numeral in existing:
                items[(code, numeral)] = existing[numeral]
                continue
            position += 1
            identifier = m.identity()
            add(m.Item, id=identifier, request_id=request_id, numeral=numeral, position=position,
                text=text(v.get("TEXTO_SOLICITADO")) or text(v.get("DESCRIPCION_BREVE")) or "(sin texto en el índice)",
                description=text(v.get("DESCRIPCION_BREVE")), legacy_status=text(v.get("ESTADO_ATENCION"), 40), revisions=[])
            items[(code, numeral)] = existing[numeral] = identifier
            counts["numerales"] += 1
        ctx.db.flush()

    for record in sheets["RELACIONES"]:
        v = record.values
        code = text(v["ID_RELACION"], 40)
        if legacy.get("REL", code):
            counts["codigos_existentes"] += 1
            continue
        requirement = text(v.get("ID_REQUERIMIENTO"))
        if requirement is None or requirement in UNCLASSIFIED:
            counts["relaciones_pendientes_clasificacion"] += 1
            continue
        request_id, document_id = legacy.get("REQ", requirement), legacy.get("D", text(v.get("ID_DOCUMENTO")))
        if not request_id or not document_id:
            warn(record, "El requerimiento o el documento no se incorporaron: la relación queda pendiente.")
            counts["relaciones_pendientes"] += 1
            continue
        point = text(v.get("PUNTO"))
        item_id = None
        if point:
            item_id = items.get((requirement, point)) or ctx.db.scalar(ctx.query(m.Item).with_only_columns(m.Item.id).where(
                m.Item.request_id == request_id, m.Item.numeral == point))
            if item_id is None:
                warn(record, "El numeral no se incorporó: la relación queda pendiente.")
                counts["relaciones_pendientes"] += 1
                continue
        raw = text(v.get("TIPO_RELACION"), 40)
        canonical = RELATION_ALIASES.get(raw, raw)
        identifier = m.identity()
        add(m.Evidence, id=identifier, request_id=request_id, item_id=item_id, document_id=document_id, source="importacion",
            justification=text(v.get("JUSTIFICACION_BREVE")) or "", state="importada",
            relation_type=canonical if canonical in m.RELATION_TYPES else None, confidence=text(v.get("CONFIANZA"), 10),
            legacy_code=code, legacy_type=raw, legacy_state=text(v.get("ESTADO_VALIDACION"), 40))
        legacy.remember("REL", code, "request_item_evidence", identifier, record)
        counts["relaciones"] += 1
        counts["relaciones_a_nivel_oficio" if item_id is None else "relaciones_por_numeral"] += 1
    ctx.db.flush()
    return dict(counts)


def attach_request(ctx, code, number_, issued, audit, record, counts):
    """Vincula el REQ a un oficio emitido existente solo si la coincidencia es inequívoca."""
    core = number_core(number_)
    candidates = []
    if core:
        for letter in ctx.db.scalars(ctx.query(m.Correspondence).where(m.Correspondence.direction == "emitida")):
            if number_core(letter.number) == core and (issued is None or letter.issued in (None, issued)):
                candidates.append(letter)
    if len(candidates) == 1:
        letter = candidates[0]
        counts["oficios_conciliados"] += 1
        free = ctx.db.scalar(ctx.query(m.Request).where(m.Request.letter_id == letter.id, m.Request.legacy_code.is_(None)))
        if free is not None:
            free.legacy_code = code
            return free.id
    else:
        if len(candidates) > 1:
            warn(record, f"El oficio {number_} coincide con {len(candidates)} comunicaciones; se registra por separado para conciliación manual.")
        letter = ctx.add(m.Correspondence, direction="emitida", kind="Oficio", number=number_, issued=issued,
                         entity=audit.entity, subject=f"Requerimiento de información {code}",
                         comment="Registrado desde el índice documental (hoja REQUERIMIENTOS).", created_by=ctx.user_id)
        papers.assign(ctx, letter)
        counts["oficios_creados"] += 1
    request = ctx.add(m.Request, letter_id=letter.id, legacy_code=code, business_days=5)
    counts["requerimientos"] += 1
    return request.id


@audits.get("/imports/{batch_id}/report")
def report(batch_id: str, ctx: Access):
    batch = ctx.get(m.ImportBatch, batch_id)
    records = ctx.db.scalars(ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id)
                             .order_by(m.ImportRow.sheet, m.ImportRow.row))
    return spreadsheet("conciliacion", ["Hoja", "Fila", "Severidad", "Incidencia"],
                       [[record.sheet, record.row, severity, message] for record in records
                        for severity, messages in (("Bloqueante", record.issues), ("Advertencia", record.warnings))
                        for message in messages])
