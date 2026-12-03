from collections import Counter
from datetime import date, datetime
import hashlib
from io import BytesIO
import re
from typing import Annotated

from fastapi import File, HTTPException, UploadFile
from openpyxl import load_workbook
from zipfile import BadZipFile, ZipFile

from . import models as m
from .extraction import MAX_ARCHIVE_TOTAL, archive_name
from .documents import spreadsheet
from .schemas import ImportProposal
from .storage import lock_key
from .workflow import Access, audits, listing, log, row

HEADERS = {
    "PAQUETES": "ID_PAQUETE ID_PROCESAMIENTO FECHA_HORA_INGRESO TIPO_PAQUETE NOMBRE_ORIGINAL_PAQUETE RUTA_ENTRADA HASH_PAQUETE NUMERO_ELEMENTOS_DETECTADOS NUMERO_DOCUMENTOS_PROCESADOS NUMERO_ELEMENTOS_REVISAR ESTADO OBSERVACION",
    "DOCUMENTOS": "ID_DOCUMENTO ID_PAQUETE ID_PROCESAMIENTO FECHA_HORA_INGRESO GRUPO_DOCUMENTAL TIPO_DOCUMENTO FECHA_DOCUMENTO NUMERO_DOCUMENTO EMISOR ID_DOCUMENTO_PADRE NOMBRE_ORIGINAL RUTA_ORIGINAL RUTA_INTERNA_ORIGINAL NOMBRE_ORGANIZADO RUTA_ORGANIZADA DESCRIPCION_BREVE HASH_SHA256 TAMANO EXTENSION ESTADO DUPLICADO_DE OBSERVACION",
    "REQUERIMIENTOS": "ID_REQUERIMIENTO ID_DOCUMENTO_REQUERIMIENTO NUMERO_OFICIO FECHA_OFICIO PUNTO TEXTO_SOLICITADO DESCRIPCION_BREVE ESTADO_ATENCION OBSERVACION",
    "RELACIONES": "ID_RELACION ID_DOCUMENTO ID_REQUERIMIENTO PUNTO TIPO_RELACION JUSTIFICACION_BREVE CONFIANZA ESTADO_VALIDACION",
    "PROCESAMIENTOS": "ID_PROCESAMIENTO FECHA_HORA_INICIO FECHA_HORA_FIN TIPO PROCESAMIENTO_ORIGEN VERSION_REGLAS NUMERO_PAQUETES NUMERO_DOCUMENTOS NUMERO_PROCESADOS NUMERO_REVISAR ESTADO UBICACION_RESPALDO RESUMEN",
}
PRIMARY = {sheet: names.split()[0] for sheet, names in HEADERS.items()}
FKS = {
    "PAQUETES": {"ID_PROCESAMIENTO": "PROCESAMIENTOS"},
    "DOCUMENTOS": {"ID_PAQUETE": "PAQUETES", "ID_PROCESAMIENTO": "PROCESAMIENTOS",
                   "ID_DOCUMENTO_PADRE": "DOCUMENTOS", "DUPLICADO_DE": "DOCUMENTOS"},
    "REQUERIMIENTOS": {"ID_DOCUMENTO_REQUERIMIENTO": "DOCUMENTOS"},
    "RELACIONES": {"ID_DOCUMENTO": "DOCUMENTOS", "ID_REQUERIMIENTO": "REQUERIMIENTOS"},
    "PROCESAMIENTOS": {"PROCESAMIENTO_ORIGEN": "PROCESAMIENTOS"},
}
LETTERS = dict(zip("BCDEFGHIJKLMN", [
    "oficio_enviado", "codigo_emitido", "emision_emitido", "entidad", "asunto_emitido", "comentario_emitido",
    "notificacion", "codigo_recibido", "documento_recibido", "emision_recibido", "asunto_recibido",
    "comentario_recibido", "medio",
], strict=True))


def literal(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def date_value(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        for template in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y"):
            try:
                return datetime.strptime(value.strip(), template).date().isoformat()
            except ValueError:
                continue
    return None


def allowed_sheet(sheet):
    if sheet.max_row > 15000 or sheet.max_column > 100:
        raise HTTPException(422, f"La hoja {sheet.title} supera los límites de importación.")


def inspect_index(book):
    index_rows = []
    for name, expected in HEADERS.items():
        if name not in book:
            raise HTTPException(422, f"Falta la hoja obligatoria {name}.")
        sheet = book[name]
        allowed_sheet(sheet)
        headers = [str(cell.value).strip() if cell.value is not None else "" for cell in sheet[1]]
        missing = set(expected.split()) - set(headers)
        if missing or len(set(filter(None, headers))) != len(list(filter(None, headers))):
            raise HTTPException(422, f"Revise las cabeceras de {name}. Faltantes: {', '.join(sorted(missing)) or 'ninguna'}.")
        for cells in sheet.iter_rows(min_row=2):
            if all(cell.value is None for cell in cells):
                continue
            fields = {header or cell.column_letter: literal(cell.value) for header, cell in zip(headers, cells)}
            index_rows.append({"sheet": name, "row": cells[0].row, "values": fields, "issues": [], "proposed": {}})

    keys, request_codes = Counter(), set()
    for entry in index_rows:
        name, values = entry["sheet"], entry["values"]
        code = values.get(PRIMARY[name])
        if name == "REQUERIMIENTOS":
            request_codes.add(code)
        keys[(name, code, values.get("PUNTO") if name == "REQUERIMIENTOS" else None)] += 1

    for entry in index_rows:
        name, values, issues = entry["sheet"], entry["values"], entry["issues"]
        code = values.get(PRIMARY[name])
        point = values.get("PUNTO")
        if not code:
            issues.append("Identificador histórico ausente.")
        elif keys[(name, code, point if name == "REQUERIMIENTOS" else None)] > 1:
            issues.append("Clave histórica duplicada.")
        for column, target in FKS[name].items():
            value = values.get(column)
            if value in (None, "", "REQSIN"):
                continue
            present = value in request_codes if target == "REQUERIMIENTOS" else (target, value, None) in keys
            if not present:
                issues.append(f"{column}: referencia huérfana ({value}).")
        if name == "RELACIONES":
            if not point or values.get("ID_REQUERIMIENTO") in ("REQSIN", None, ""):
                entry["proposed"]["alcance"] = "oficio_o_pendiente"
            elif ("REQUERIMIENTOS", values.get("ID_REQUERIMIENTO"), point) not in keys:
                issues.append("El numeral asociado no existe para este requerimiento.")
        if name == "DOCUMENTOS":
            digest = values.get("HASH_SHA256")
            if not digest or not re.fullmatch(r"[a-fA-F0-9]{64}", str(digest)):
                issues.append("SHA-256 ausente o inválido.")
            if values.get("GRUPO_DOCUMENTAL") and values["GRUPO_DOCUMENTAL"] not in m.GROUPS:
                issues.append("Grupo documental no reconocido. Requiere conciliación.")
            if not values.get("RUTA_ORIGINAL") and not values.get("RUTA_ORGANIZADA"):
                issues.append("Ruta documental no informada.")
        for key, value in values.items():
            if key.startswith("FECHA") and value and not date_value(value):
                issues.append(f"{key}: fecha no reconocida.")
    return index_rows


def inspect_correspondence(book):
    if "EP-MC" not in book:
        raise HTTPException(422, "No se encontró la hoja EP-MC.")
    sheet = book["EP-MC"]
    allowed_sheet(sheet)
    if sheet.max_column < 14 or sheet.max_row < 3:
        raise HTTPException(422, "La hoja EP-MC no contiene las columnas B:N y las cabeceras esperadas.")
    merged = {}
    for region in sheet.merged_cells.ranges:
        if region.min_row < 4 or region.min_col != region.max_col:
            continue
        if region.min_col not in (2, 3, 4, 5, 6, 8):
            continue
        for index in range(region.min_row + 1, region.max_row + 1):
            merged[(index, region.min_col)] = sheet.cell(region.min_row, region.min_col).value
    records = []
    used_outgoing = set()
    received_codes = Counter()
    for index in range(4, sheet.max_row + 1):
        cells = {column: sheet[f"{column}{index}"].value for column in LETTERS}
        if not any(value is not None for value in cells.values()):
            continue
        data = {key: cells[column] if cells[column] is not None else merged.get((index, offset))
                for offset, (column, key) in enumerate(LETTERS.items(), 2)}
        issues, proposed = [], {}
        for key in ("emision_emitido", "emision_recibido", "notificacion"):
            proposed[key] = date_value(data[key])
            if data[key] and not proposed[key]:
                issues.append(f"{key}: fecha no reconocida.")
        code = str(data["codigo_emitido"] or data["oficio_enviado"] or "").strip()
        proposed["emitido"] = bool(code and code not in used_outgoing)
        if code in used_outgoing and (cells["B"] is not None or cells["C"] is not None):
            issues.append("Identificador emitido repetido en filas independientes.")
        used_outgoing.add(code)
        proposed["recibido"] = any(data[key] for key in ("codigo_recibido", "documento_recibido", "asunto_recibido"))
        incoming = str(data["codigo_recibido"] or "").strip()
        if incoming:
            received_codes[incoming] += 1
            if received_codes[incoming] > 1:
                issues.append("Código recibido repetido. Requiere conciliación.")
        free = str(data["comentario_recibido"] or "")
        received = re.search(r"(?:recepci[oó]n|recibido)(?:\s+el|\s*:)?\s+(\d{1,2}/\d{1,2}/\d{4})", free, re.I)
        proposed["recepcion"] = date_value(received.group(1)) if received else None
        proposed["sgd"] = re.findall(r"\bSGD[ -][A-Z0-9]+(?:-[A-Z0-9]+)*\b", free, re.I)
        proposed["enlaces"] = re.findall(r"https?://[^\s<>]+", free)
        proposed["medio"] = str(data["medio"] or "")[:60]
        proposed["contexto"] = {key: literal(value) for key, value in data.items()}
        records.append({"sheet": "EP-MC", "row": index, "values": {column: literal(value) for column, value in cells.items()},
                        "proposed": proposed, "issues": issues})
    return records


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
    counts.update(incidencias=sum(bool(record["issues"]) for record in rows), filas=len(rows), confirmado=False)
    batch = ctx.add(m.ImportBatch, kind=kind, sha256=digest, filename=(file.filename or "importacion.xlsx")[:250],
                    counts=counts)
    ctx.db.add_all(m.ImportRow(audit_id=ctx.audit_id, batch_id=batch.id, **record) for record in rows)
    log(ctx, "excel_previsualizado", batch.id)
    return row(batch)


@audits.get("/imports/{batch_id}")
def import_detail(batch_id: str, ctx: Access, offset: int = 0):
    batch = ctx.get(m.ImportBatch, batch_id)
    records = ctx.db.scalars(ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id)
                             .order_by(m.ImportRow.sheet, m.ImportRow.row).offset(max(offset, 0)).limit(100))
    return {**row(batch), "rows": [row(record) for record in records]}


@audits.put("/imports/{batch_id}/rows/{row_id}")
def revise_proposal(batch_id: str, row_id: str, data: ImportProposal, ctx: Access):
    batch = ctx.db.scalar(ctx.query(m.ImportBatch).where(m.ImportBatch.id == batch_id).with_for_update())
    if batch is None:
        raise HTTPException(404, "Importación no disponible.")
    entry = ctx.get(m.ImportRow, row_id)
    if entry.batch_id != batch_id or batch.kind != "correspondencia" or not entry.proposed.get("recibido"):
        raise HTTPException(404, "La fila de recepción no está disponible.")
    if batch.counts["confirmado"]:
        raise HTTPException(409, "La importación ya fue confirmada.")
    entry.proposed = {
        **entry.proposed,
        "recepcion": data.received.isoformat() if data.received else None,
        "medio": data.channel,
        "sgd": data.sgd_codes,
    }
    log(ctx, "propuesta_de_recepcion_editada", entry.id)
    return row(entry)


@audits.post("/imports/{batch_id}/confirm")
def confirm(batch_id: str, ctx: Access):
    batch = ctx.db.scalar(ctx.query(m.ImportBatch).where(m.ImportBatch.id == batch_id).with_for_update())
    if batch is None:
        raise HTTPException(404, "Importación no disponible.")
    if batch.counts["confirmado"]:
        return row(batch)
    created = 0
    if batch.kind == "correspondencia":
        records = ctx.db.scalars(ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id).order_by(m.ImportRow.row))
        for record in records:
            if record.issues:
                continue
            proposed = record.proposed
            fields = proposed["contexto"]
            for direction, flag in (("emitida", "emitido"), ("recibida", "recibido")):
                if not proposed[flag]:
                    continue
                number = fields["oficio_enviado" if flag == "emitido" else "documento_recibido"]
                subject = fields[f"asunto_{flag}"]
                if not subject:
                    record.issues = [*record.issues, f"Asunto {flag} ausente. No se incorporó la comunicación."]
                    continue
                code = str(fields[f"codigo_{flag}"] or "")[:80] or None
                if code and ctx.db.scalar(ctx.query(m.Correspondence).where(
                    m.Correspondence.direction == direction, m.Correspondence.paper_code == code,
                )):
                    record.issues = [*record.issues, f"Código {code} ya registrado en la auditoría."]
                    continue
                letter = ctx.add(m.Correspondence, direction=direction, kind="Documento importado",
                                 number=str(number)[:120] if number else None,
                                 issued=date.fromisoformat(proposed[f"emision_{flag}"]) if proposed[f"emision_{flag}"] else None,
                                 entity=str(fields["entidad"] or "")[:250], subject=str(subject)[:350],
                                 paper_code=code, comment=str(fields[f"comentario_{flag}"] or ""))
                if flag == "recibido" and any((proposed["recepcion"], proposed["medio"], proposed["sgd"])):
                    ctx.add(m.Receipt, letter_id=letter.id, channel=proposed["medio"],
                            received=date.fromisoformat(proposed["recepcion"]) if proposed["recepcion"] else None,
                            sgd_codes=proposed["sgd"])
                created += 1
    ctx.db.flush()
    issues = sum(bool(record.issues) for record in ctx.db.scalars(
        ctx.query(m.ImportRow).where(m.ImportRow.batch_id == batch.id)
    ))
    batch.counts = {**batch.counts, "confirmado": True, "incidencias": issues, "comunicaciones_creadas": created}
    log(ctx, "excel_confirmado", batch.id)
    return row(batch)


@audits.get("/imports/{batch_id}/report")
def report(batch_id: str, ctx: Access):
    batch = ctx.get(m.ImportBatch, batch_id)
    records = listing(ctx, m.ImportRow, m.ImportRow.batch_id == batch.id, order=m.ImportRow.row)
    return spreadsheet("conciliacion", ["Hoja", "Fila", "Incidencia"],
                       [[record["sheet"], record["row"], issue] for record in records for issue in record["issues"]])
