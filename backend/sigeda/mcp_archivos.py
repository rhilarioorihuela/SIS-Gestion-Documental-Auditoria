"""Entrega de la evidencia a la IA externa (ChatGPT) por MCP, sin esperar la lectura del servidor (15/12/2026).

Decisión del usuario: SADE identifica y entrega la evidencia; la IA externa la lee con su propio cómputo. Por eso estas
herramientas trabajan **bajo demanda desde el archivo original** y no dependen de la cola de OCR ni de la indexación:

- indice_pedido: el índice del pedido (oficio original, reiterativos, numerales, respuestas, anexos y relaciones) con
  los mismos datos con que SADE arma INDICE_DOCUMENTAL.xlsx, y el estado de acceso de cada archivo.
- obtener_documento: el archivo original como recurso incrustado (si es pequeño) y un enlace individual de corta
  vigencia (15 min), firmado y atado a la conexión de la auditoría (pausarla o cambiar la clave lo anula).
- leer_paginas: PDF por páginas, como texto digital o como imágenes (para que la IA lea los escaneos con su visión).
- leer_excel: hojas, rangos con sus coordenadas y búsqueda de celdas.

Todo valida que el archivo pertenezca al pedido. Nada escribe en la base salvo la bitácora (la registra mcp_server).
"""

import base64
import hashlib
import hmac
import io
import json
import re
import time
import zipfile
from pathlib import Path

import openpyxl
import pymupdf
from openpyxl.utils import get_column_letter, range_boundaries
from sqlalchemy import select

from . import cadena, evaluacion, models as m
from .config import JWT_SECRET
from .storage import LocalStorage

LINK_SECONDS = 15 * 60
EMBED_BYTES = 4 * 1024 * 1024        # el original va incrustado solo si es pequeño; si no, solo el enlace
MAX_IMAGE_PAGES = 4                  # páginas por llamada en modo imagen (cada imagen pesa en la conversación)
MAX_TEXT_PAGES = 30
MAX_CELLS = 3000
INVENTORY_PAGE = 60
DIGITAL_MIN = 40                     # caracteres útiles para considerar que la página tiene texto digital
EXCEL = (".xlsx", ".xlsm")
MAX_EXCEL_BYTES = 60 * 1024 * 1024


class Problem(Exception):
    """Dato que la IA debe corregir: se le responde como error legible."""


# --- Archivo original ---------------------------------------------------------------------------------------
def original_path(ctx, document_id):
    version = ctx.db.scalar(ctx.query(m.Version).where(m.Version.document_id == document_id)
                            .order_by(m.Version.number.desc()).limit(1))
    if version is None:
        return None
    path = LocalStorage().path(version.storage_key)
    return path if path.is_file() else None


def extension(name):
    return Path(name or "").suffix.lower()


def access_kind(name):
    """Cómo puede la IA leer el archivo, según su formato."""
    suffix = extension(name)
    if suffix == ".pdf":
        return "pdf: leer_paginas (texto o imagen) u obtener_documento"
    if suffix in EXCEL:
        return "excel: leer_excel (hojas, rangos, buscar) u obtener_documento"
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        return "imagen: leer_paginas (modo imagen) u obtener_documento"
    if suffix in (".txt", ".csv", ".docx"):
        return "texto: leer_paginas (modo texto) u obtener_documento"
    return "solo obtener_documento (formato sin lector en SADE)"


def pick(ctx, letter, args, documents):
    code = str(args.get("codigo") or "").strip()
    entry = documents.get(code)
    if entry is None:
        raise Problem(f"El código «{code}» no pertenece a este pedido. Use indice_pedido o listar_documentos.")
    path = original_path(ctx, entry["document_id"])
    if path is None:
        raise Problem(f"{code}: el original no está en el almacenamiento de SADE (registro histórico sin archivo). "
                      "Indíquelo como pendiente de verificación.")
    return entry, path


# --- Enlace individual de corta vigencia ----------------------------------------------------------------------
def _signature(audit_id, session_id, document_id, version, expires):
    message = f"sade-archivo:{audit_id}:{session_id}:{document_id}:{version}:{expires}".encode()
    mac = hmac.new(JWT_SECRET.encode(), message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def signed_token(session, document_id, now=None):
    expires = int((now or time.time()) + LINK_SECONDS)
    signature = _signature(session.audit_id, session.id, document_id, session.key_version, expires)
    return f"{session.audit_id}.{session.id}.{document_id}.{expires}.{signature}"


def check_token(db, token):
    """Valida el enlace: firma, vigencia y que la conexión siga activa con la misma clave. Devuelve (sesión, documento)."""
    from .security import set_scope

    try:
        audit_id, session_id, document_id, expires, signature = token.split(".", 4)
        expires = int(expires)
    except ValueError:
        return None
    if expires < time.time():
        return None
    set_scope(db, "audit_id", audit_id)
    session = db.scalar(select(m.AISession).where(m.AISession.audit_id == audit_id, m.AISession.id == session_id))
    if session is None or session.revoked or (session.expires is not None and session.expires <= m.now()):
        return None
    expected = _signature(audit_id, session_id, document_id, session.key_version, expires)
    if not hmac.compare_digest(expected, signature):
        return None
    return session, document_id


def file_link(session, entry):
    base = evaluacion.public_base()
    if not base:
        return None
    return f"{base}/mcp/archivo/{signed_token(session, entry['document_id'])}"


# --- Índice del pedido (los datos de INDICE_DOCUMENTAL.xlsx, para un pedido) ------------------------------------
def page_count(path):
    try:
        with pymupdf.open(path, filetype="pdf") as pdf:
            return len(pdf)
    except Exception:  # noqa: BLE001 - archivo dañado o cifrado: se informa como no legible
        return None


def tool_index(ctx, session, letter, args, documents):
    """Pedido → oficios → numerales (con sus archivos) → respuestas → inventario completo (por páginas)."""
    view = evaluacion.evaluation_view(ctx, letter)
    letters = cadena.chain_letters(ctx, letter)
    by_document = {}
    relations = list(ctx.db.scalars(ctx.query(m.Evidence).where(
        m.Evidence.request_id.in_(select(m.Request.id).where(m.Request.audit_id == ctx.audit_id,
                                                            m.Request.letter_id.in_([entry.id for entry in letters]))),
        m.Evidence.state != "rechazada")))
    numerals = {item.id: item.numeral for item in ctx.db.scalars(ctx.query(m.Item).where(
        m.Item.id.in_([relation.item_id for relation in relations if relation.item_id])))}
    for relation in relations:
        by_document.setdefault(relation.document_id, []).append(
            {"PUNTO": numerals.get(relation.item_id), "TIPO_RELACION": relation.relation_type,
             "ESTADO_VALIDACION": relation.state.upper()})
    answers = {}
    for entry in documents.values():
        if entry["origen"] == "entidad":
            answers.setdefault(entry["documento"], {"recibido": entry["recibido"], "archivos": 0})["archivos"] += 1
    received = list(ctx.db.scalars(ctx.query(m.Correspondence).where(m.Correspondence.paper_code.in_(list(answers)))))
    page = max(1, int(args.get("pagina") or 1))
    inventory = list(documents.values())
    chunk = inventory[(page - 1) * INVENTORY_PAGE: page * INVENTORY_PAGE]
    pages = max(1, -(-len(inventory) // INVENTORY_PAGE))
    files = []
    for entry in chunk:
        files.append({
            "ID_DOCUMENTO": entry["codigo"], "NOMBRE_ORIGINAL": entry["nombre"], "RUTA_ORIGINAL": entry["carpeta"],
            "EXTENSION": extension(entry["nombre"]).lstrip(".") or None, "DOCUMENTO_DE_REMISION": entry["documento"],
            "ORIGEN": entry["origen"], "FECHA_RECEPCION": entry["recibido"], "DESCRIPCION_BREVE": entry["descripcion"],
            "RELACIONES": by_document.get(entry["document_id"], []),
            "SIN_VINCULAR_A_PUNTO": not by_document.get(entry["document_id"]),
            "TEXTO_EN_SADE": f"{entry['fragmentos']} fragmento(s), lectura {entry['lectura']}",
            "COMO_LEERLO": access_kind(entry["nombre"])})
    result = {"pedido": {"codigo": view["root"]["paper_code"], "numero": view["root"]["number"], "asunto": view["root"]["subject"]},
              "oficios": [{"codigo": entry["paper_code"], "numero": entry["number"], "es_original": entry["root"],
                           "archivo_principal": entry["paper_code"], "vence": entry["due"]} for entry in view["letters"]],
              "numerales": [{"PUNTO": point["numeral"], "TEXTO_SOLICITADO": point["text"], "DESCRIPCION_BREVE": point["summary"],
                             "PRECISIONES_DE_REITERATIVOS": [f"{step['paper_code']} punto {step['numeral']}: {step['text']}"
                                                            for step in point["requested_in"] if step["text"]],
                             "ARCHIVOS_RELACIONADOS": [{"ID_DOCUMENTO": entry["file_code"], "TIPO_RELACION": entry["relation_type"],
                                                        "ESTADO_VALIDACION": (entry["state"] or "").upper()}
                                                       for entry in point["received"]],
                             "EVALUACION_VIGENTE": (point["assessment"] or {}).get("coverage")} for point in view["points"]],
              "respuestas": [{"codigo": entry.paper_code, "documento": " ".join(filter(None, [entry.kind, entry.number])),
                              "fecha": entry.issued.isoformat() if entry.issued else None, "asunto": entry.subject,
                              "recibido": answers[entry.paper_code]["recibido"], "archivos": answers[entry.paper_code]["archivos"]}
                             for entry in received],
              "archivos": {"pagina": page, "paginas": pages, "total": len(inventory),
                           "continua": f"Hay más archivos: pida indice_pedido con pagina={page + 1}" if page < pages
                           else "Fin del inventario", "lista": files},
              "como_usar": ("Por cada numeral: lea TEXTO_SOLICITADO y sus precisiones; revise ARCHIVOS_RELACIONADOS y también los "
                            "archivos SIN_VINCULAR_A_PUNTO que puedan responderlo; ábralos con leer_paginas, leer_excel u "
                            "obtener_documento aunque TEXTO_EN_SADE diga 0 fragmentos. Un archivo recibido que no pueda abrir es "
                            "«pendiente de verificación».")}
    return result


# --- Original completo ----------------------------------------------------------------------------------------
def tool_original(ctx, session, letter, args, documents):
    entry, path = pick(ctx, letter, args, documents)
    size = path.stat().st_size
    mime = ctx.db.scalar(ctx.query(m.Document).with_only_columns(m.Document.mime).where(m.Document.id == entry["document_id"]))
    suffix = extension(entry["nombre"])
    if suffix == ".pdf":
        mime = "application/pdf"
    elif suffix in EXCEL:
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    details = {"codigo": entry["codigo"], "nombre": entry["nombre"], "tamano_bytes": size, "tipo": mime,
               "como_leerlo": access_kind(entry["nombre"])}
    if suffix == ".pdf":
        details["paginas"] = page_count(path)
    elif suffix in EXCEL:
        details["hojas"] = [sheet["hoja"] for sheet in sheets(path)]
    elif suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = [info.filename for info in archive.infolist() if not info.is_dir()]
        details["contenido_zip"] = names[:300]
    link = file_link(session, entry)
    content = []
    form = str(args.get("forma") or "ambos")
    if form in ("ambos", "archivo") and size <= EMBED_BYTES:
        content.append({"type": "resource", "resource": {
            "uri": f"sade://{ctx.audit_id}/{entry['codigo']}/{entry['nombre']}", "mimeType": mime,
            "blob": base64.b64encode(path.read_bytes()).decode()}})
        details["archivo_incrustado"] = True
    elif form in ("ambos", "archivo"):
        details["archivo_incrustado"] = False
        details["motivo"] = f"Supera {EMBED_BYTES // 1048576} MB: use el enlace, leer_paginas o leer_excel."
    if link and form in ("ambos", "enlace"):
        content.append({"type": "resource_link", "uri": link, "name": entry["nombre"], "mimeType": mime, "size": size,
                        "description": f"{entry['codigo']} · enlace individual, vigente 15 minutos"})
        details["enlace"] = link
        details["enlace_vigencia"] = "15 minutos; pida otro con obtener_documento si vence"
    content.insert(0, {"type": "text", "text": json.dumps(details, ensure_ascii=False, indent=1)})
    return {"content": content, "isError": False}


# --- PDF y otros por páginas ---------------------------------------------------------------------------------
def page_range(args, total, limit):
    first = max(1, int(args.get("desde") or 1))
    last = int(args.get("hasta") or first + limit - 1)
    last = min(total, last, first + limit - 1)
    if first > total:
        raise Problem(f"El documento tiene {total} página(s).")
    return first, last


def stored_text(ctx, document_id, numbers):
    """Texto ya extraído por SADE (OCR) de esas páginas, si existe."""
    anchors = {f"Página {number}": number for number in numbers}
    rows = ctx.db.execute(select(m.Chunk.anchor, m.Chunk.text).where(
        m.Chunk.audit_id == ctx.audit_id, m.Chunk.document_id == document_id, m.Chunk.anchor.in_(list(anchors)))
        .order_by(m.Chunk.ordinal)).all()
    result = {}
    for anchor, text in rows:
        result[anchors[anchor]] = (result.get(anchors[anchor], "") + "\n" + text).strip()
    return result


def tool_pages(ctx, session, letter, args, documents):
    entry, path = pick(ctx, letter, args, documents)
    mode = str(args.get("modo") or "texto")
    suffix = extension(entry["nombre"])
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        data = path.read_bytes()
        if len(data) > EMBED_BYTES:
            raise Problem("La imagen es muy grande: use obtener_documento.")
        mime = {".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}.get(suffix, "image/jpeg")
        return {"content": [{"type": "text", "text": f"{entry['codigo']} · {entry['nombre']} · imagen completa"},
                            {"type": "image", "data": base64.b64encode(data).decode(), "mimeType": mime}], "isError": False}
    if suffix in (".txt", ".csv"):
        text = path.read_text(encoding="utf-8", errors="replace")
        return f"{entry['codigo']} · {entry['nombre']}\n\n{text[:120_000]}"
    if suffix == ".docx":
        from .extraction import docx_parts
        lines = [f"[{anchor}] {text}" for text, anchor, _, _ in docx_parts(path) if text.strip()]
        return f"{entry['codigo']} · {entry['nombre']}\n\n" + "\n".join(lines)[:120_000]
    if suffix in EXCEL:
        raise Problem("Es un Excel: use leer_excel (hojas, rangos y búsqueda de celdas).")
    if suffix != ".pdf":
        raise Problem("Formato sin lector por páginas en SADE: use obtener_documento.")
    with pymupdf.open(path, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise Problem("El PDF está protegido con contraseña: pendiente de verificación.")
        total = len(pdf)
        if mode == "imagen":
            first, last = page_range(args, total, MAX_IMAGE_PAGES)
            dpi = min(150, max(72, int(args.get("resolucion") or 110)))
            content = [{"type": "text", "text": (
                f"{entry['codigo']} · {entry['nombre']} · páginas {first}–{last} de {total} como imagen ({dpi} ppp). "
                "Lea el contenido de cada imagen y cite «página N»."
                + (f" Para seguir: desde={last + 1}." if last < total else " Fin del documento."))}]
            for number in range(first, last + 1):
                pixmap = pdf[number - 1].get_pixmap(dpi=dpi)
                content.append({"type": "text", "text": f"Página {number}:"})
                content.append({"type": "image", "data": base64.b64encode(pixmap.tobytes("jpeg", jpg_quality=72)).decode(),
                                "mimeType": "image/jpeg"})
            return {"content": content, "isError": False}
        first, last = page_range(args, total, MAX_TEXT_PAGES)
        ocr = stored_text(ctx, entry["document_id"], range(first, last + 1))
        parts, scanned = [], []
        for number in range(first, last + 1):
            text = pdf[number - 1].get_text().strip()
            if len(re.sub(r"\W", "", text)) >= DIGITAL_MIN:
                parts.append(f"[Página {number} · texto digital]\n{text}")
            elif ocr.get(number):
                parts.append(f"[Página {number} · texto OCR de SADE, puede tener errores]\n{ocr[number]}")
            else:
                scanned.append(number)
                parts.append(f"[Página {number} · sin texto digital: es una imagen o escaneo. Pídala con modo=imagen]"
                             + (f"\n(texto mínimo: {text})" if text else ""))
    header = (f"{entry['codigo']} · {entry['nombre']} · páginas {first}–{last} de {total}"
              + (f" · para seguir: desde={last + 1}" if last < total else " · fin del documento")
              + (f" · escaneadas sin texto: {', '.join(map(str, scanned))} (use modo=imagen)" if scanned else ""))
    return header + "\n\n" + "\n\n".join(parts)


# --- Excel ----------------------------------------------------------------------------------------------------
def open_book(path):
    # El almacenamiento guarda los originales sin extensión: openpyxl debe recibir el contenido, no el nombre.
    if path.stat().st_size > MAX_EXCEL_BYTES:
        raise Problem("El Excel supera 60 MB: use obtener_documento (enlace) para leerlo completo.")
    try:
        return openpyxl.load_workbook(io.BytesIO(path.read_bytes()), read_only=True, data_only=True, keep_links=False)
    except Exception as error:  # noqa: BLE001 - libro dañado o con formato no compatible
        raise Problem(f"No se pudo abrir el Excel ({type(error).__name__}): pendiente de verificación; "
                      "pruebe con obtener_documento.") from None


def sheets(path):
    book = open_book(path)
    try:
        return [{"hoja": sheet.title, "dimension": sheet.calculate_dimension() if sheet.max_row else "vacía",
                 "filas": sheet.max_row, "columnas": sheet.max_column} for sheet in book.worksheets]
    finally:
        book.close()


def shown_value(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def tool_excel(ctx, session, letter, args, documents):
    entry, path = pick(ctx, letter, args, documents)
    if extension(entry["nombre"]) not in EXCEL:
        raise Problem("No es un Excel .xlsx: use leer_paginas u obtener_documento" +
                      (" (los .xls antiguos solo con obtener_documento)." if extension(entry["nombre"]) == ".xls" else "."))
    book = open_book(path)
    try:
        wanted, area, query = str(args.get("hoja") or "").strip(), str(args.get("rango") or "").strip(), str(args.get("buscar") or "").strip()
        if query:
            found, needle = [], query.lower()
            for sheet in book.worksheets:
                if wanted and sheet.title != wanted:
                    continue
                for row in sheet.iter_rows(max_col=min(sheet.max_column or 1, 200)):
                    for cell in row:
                        if cell.value is not None and needle in str(cell.value).lower():
                            found.append({"hoja": sheet.title, "celda": cell.coordinate, "valor": shown_value(cell.value)})
                            if len(found) >= 200:
                                break
            return {"codigo": entry["codigo"], "buscar": query, "encontradas": found or "Sin coincidencias"}
        if not wanted:
            return {"codigo": entry["codigo"], "nombre": entry["nombre"],
                    "hojas": [{"hoja": sheet.title, "dimension": sheet.calculate_dimension() if sheet.max_row else "vacía",
                               "filas": sheet.max_row, "columnas": sheet.max_column} for sheet in book.worksheets],
                    "siguiente_paso": "Lea con hoja=<nombre> y rango (p. ej. A1:H40), o busque con buscar=<texto>."}
        if wanted not in book.sheetnames:
            raise Problem(f"La hoja «{wanted}» no existe. Hojas: {', '.join(book.sheetnames)}.")
        sheet = book[wanted]
        if area:
            try:
                min_col, min_row, max_col, max_row = range_boundaries(area.upper())
            except ValueError:
                raise Problem("Rango no válido: use la forma A1:H40.") from None
        else:
            min_col, min_row, max_col, max_row = 1, 1, min(sheet.max_column or 1, 30), min(sheet.max_row or 1, 60)
        max_col = max_col or sheet.max_column or 1
        max_row = max_row or sheet.max_row or 1
        if (max_col - min_col + 1) * (max_row - min_row + 1) > MAX_CELLS:
            max_row = min_row + max(1, MAX_CELLS // (max_col - min_col + 1)) - 1
        rows = []
        for row in sheet.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
            cells = {cell.coordinate: shown_value(cell.value) for cell in row if cell.value is not None}
            if cells:
                rows.append(cells)
        read = f"{get_column_letter(min_col)}{min_row}:{get_column_letter(max_col)}{max_row}"
        more = (sheet.max_row or 0) > max_row
        return {"codigo": entry["codigo"], "hoja": wanted, "rango_leido": read, "dimension_hoja": sheet.calculate_dimension(),
                "celdas_por_fila": rows or "Rango vacío",
                "continua": f"Hay más filas: pida rango desde la fila {max_row + 1}" if more else "Fin de la hoja"}
    finally:
        book.close()
