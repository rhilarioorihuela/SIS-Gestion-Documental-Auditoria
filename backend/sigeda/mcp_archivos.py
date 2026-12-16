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
# Límites por respuesta, medidos ANTES de serializar: cada llamada entrega registros, páginas o celdas completos y
# dice en 'siguiente' cómo continuar (nunca se recorta el JSON).
RESPONSE_BUDGET = 100_000            # caracteres del JSON de una respuesta
TEXT_BUDGET = 80_000                 # texto de páginas o celdas por llamada
IMAGE_BUDGET = 6_000_000             # base64 de las imágenes de páginas por llamada
MAX_MATCHES = 200
MAX_SEARCH_CELLS = 400_000           # celdas con valor examinadas por llamada al buscar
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
        raise Problem(f"El código «{code}» no pertenece a {'esta auditoría' if letter.paper_code[:1] == 'P' else 'este pedido'}. "
                      "Use indice_pedido o listar_documentos.")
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


def size_of(value):
    """Caracteres que ocupa un valor ya serializado (así se mide el límite antes de serializar la respuesta)."""
    return len(json.dumps(value, ensure_ascii=False, default=str))


def tool_index(ctx, session, letter, args, documents):
    """Pedido → oficios → numerales (con sus archivos) → respuestas → inventario completo, en tramos que caben enteros."""
    inventory = list(documents.values())
    first = number_arg(args, "desde", 0) or ((number_arg(args, "pagina", 1) - 1) * INVENTORY_PAGE + 1)
    if first > max(1, len(inventory)):
        raise Problem(f"El inventario tiene {len(inventory)} archivo(s): use desde entre 1 y {len(inventory)}.")
    result = {"pedido": None}
    if first == 1:  # la cabecera (oficios, numerales y respuestas) va solo en el primer tramo
        result.update(index_header(ctx, letter, documents))
    else:
        result["pedido"] = {"codigo": letter.paper_code, "numero": letter.number}
        result["nota"] = "Oficios, numerales y respuestas: en el primer tramo (indice_pedido sin desde)."
    relations = relations_by_document(ctx, letter)
    budget = RESPONSE_BUDGET - size_of(result) - 2000
    files, used = [], 0
    for number, entry in enumerate(inventory[first - 1:], first):
        record = inventory_record(number, entry, relations)
        cost = size_of(record)
        if files and (used + cost > budget or len(files) >= INVENTORY_PAGE):
            break
        if cost > budget:  # un solo registro no cabe: se entrega lo esencial y cómo obtener el resto
            record = {key: record[key] for key in ("N", "ID_DOCUMENTO", "NOMBRE_ORIGINAL", "EXTENSION", "COMO_LEERLO")}
            record["AVISO"] = "Registro recortado por su tamaño: use obtener_documento con este código para ver sus datos."
            cost = size_of(record)
        files.append(record)
        used += cost
    last = first + len(files) - 1
    result["archivos"] = {
        "total": len(inventory), "entregados_desde": first, "entregados_hasta": last,
        "inventario_completo": last >= len(inventory),
        "siguiente": {"herramienta": "indice_pedido", "desde": last + 1} if last < len(inventory) else None,
        "lista": files}
    result["como_usar"] = (
        "Recorra TODO el inventario: mientras 'siguiente' no sea null, vuelva a llamar a indice_pedido con ese 'desde'. "
        "Por cada numeral lea TEXTO_SOLICITADO y sus precisiones, revise ARCHIVOS_RELACIONADOS y también los archivos "
        "SIN_VINCULAR_A_PUNTO que puedan responderlo, y ábralos con leer_paginas, leer_excel u obtener_documento aunque "
        "TEXTO_EN_SADE diga 0 fragmentos. Un archivo recibido que no pueda abrir es «pendiente de verificación».")
    return result


def relations_by_document(ctx, letter):
    letters = cadena.chain_letters(ctx, letter)
    relations = list(ctx.db.scalars(ctx.query(m.Evidence).where(
        m.Evidence.request_id.in_(select(m.Request.id).where(m.Request.audit_id == ctx.audit_id,
                                                            m.Request.letter_id.in_([entry.id for entry in letters]))),
        m.Evidence.state != "rechazada")))
    numerals = {item.id: item.numeral for item in ctx.db.scalars(ctx.query(m.Item).where(
        m.Item.id.in_([relation.item_id for relation in relations if relation.item_id])))}
    result = {}
    for relation in relations:
        result.setdefault(relation.document_id, []).append(
            {"PUNTO": numerals.get(relation.item_id), "TIPO_RELACION": relation.relation_type,
             "ESTADO_VALIDACION": relation.state.upper()})
    return result


def own_data(entry):
    """Datos propios del archivo que ayudan a decidir si abrirlo (solo los registrados)."""
    values = {"TIPO_DOCUMENTO": entry["tipo"], "FECHA_DOCUMENTO": entry["fecha"].isoformat() if entry["fecha"] else None,
              "PERIODO_QUE_CUBRE": entry["periodo"], "COPIA_DE": entry["copia_de"]}
    return {key: value for key, value in values.items() if value}


def inventory_record(number, entry, relations):
    linked = relations.get(entry["document_id"], [])
    return {"N": number, "ID_DOCUMENTO": entry["codigo"], "NOMBRE_ORIGINAL": entry["nombre"], "RUTA_ORIGINAL": entry["carpeta"],
            "EXTENSION": extension(entry["nombre"]).lstrip(".") or None, "DOCUMENTO_DE_REMISION": entry["documento"],
            "ORIGEN": entry["origen"], "FECHA_RECEPCION": entry["recibido"], "DESCRIPCION_BREVE": entry["descripcion"], **own_data(entry),
            "RELACIONES": linked, "SIN_VINCULAR_A_PUNTO": not linked,
            "TEXTO_EN_SADE": f"{entry['fragmentos']} fragmento(s), lectura {entry['lectura']}",
            "COMO_LEERLO": access_kind(entry["nombre"])}


def index_header(ctx, letter, documents):
    view = evaluacion.evaluation_view(ctx, letter)
    answers = {}
    for entry in documents.values():
        if entry["origen"] == "entidad":
            answers.setdefault(entry["documento"], {"recibido": entry["recibido"], "archivos": 0})["archivos"] += 1
    received = list(ctx.db.scalars(ctx.query(m.Correspondence).where(m.Correspondence.paper_code.in_(list(answers)))))
    numerals = []
    for point in view["points"]:
        record = {"PUNTO": point["numeral"], "TEXTO_SOLICITADO": point["text"], "DESCRIPCION_BREVE": point["summary"],
                  "PRECISIONES_DE_REITERATIVOS": [f"{step['paper_code']} punto {step['numeral']}: {step['text']}"
                                                 for step in point["requested_in"] if step["text"]],
                  "ARCHIVOS_RELACIONADOS": [{"ID_DOCUMENTO": entry["file_code"], "TIPO_RELACION": entry["relation_type"],
                                             "ESTADO_VALIDACION": (entry["state"] or "").upper()} for entry in point["received"]],
                  "EVALUACION_VIGENTE": (point["assessment"] or {}).get("coverage")}
        if size_of(record) > RESPONSE_BUDGET // 4:  # texto anómalo: no se recorta en silencio
            record["TEXTO_SOLICITADO"] = None
            record["AVISO"] = ("El texto de este numeral es demasiado extenso para el índice: léalo en el oficio "
                               f"{letter.paper_code} con leer_paginas.")
        numerals.append(record)
    return {"pedido": {"codigo": view["root"]["paper_code"], "numero": view["root"]["number"], "asunto": view["root"]["subject"]},
            "oficios": [{"codigo": entry["paper_code"], "numero": entry["number"], "es_original": entry["root"],
                         "archivo_principal": entry["paper_code"], "vence": entry["due"]} for entry in view["letters"]],
            "numerales": numerals,
            "respuestas": [{"codigo": entry.paper_code, "documento": " ".join(filter(None, [entry.kind, entry.number])),
                            "fecha": entry.issued.isoformat() if entry.issued else None, "asunto": entry.subject,
                            "recibido": answers[entry.paper_code]["recibido"], "archivos": answers[entry.paper_code]["archivos"]}
                           for entry in received]}


def number_arg(args, name, default):
    value = args.get(name)
    if value in (None, ""):
        return default
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise Problem(f"«{name}» debe ser un número entero.") from None
    if value < 1:
        raise Problem(f"«{name}» debe ser 1 o mayor.")
    return value


# --- Índice de un numeral (un chat por punto) -------------------------------------------------------------------
GROUPS = (
    ("OFICIO_DEL_PEDIDO", "Oficio de la comisión (original o reiterativo): consúltelo si necesita el texto exacto del pedido."),
    ("RELACIONADO_AL_PUNTO", "Relacionado en SADE con este numeral: revisión OBLIGATORIA, todos, uno por uno."),
    ("SIN_RELACIONAR", ("Archivo del pedido aún no relacionado con ningún numeral: revisión OBLIGATORIA después de "
                        "los relacionados (puede contener lo que falta).")),
    ("RELACIONADO_A_OTRO_PUNTO", ("Relacionado con otro(s) numeral(es): revíselo si su nombre, descripción o una "
                                  "búsqueda de palabras clave indica que también atiende este numeral.")),
)


def find_point(view, wanted):
    numeral = str(wanted or "").strip().rstrip(".")
    if not numeral:
        raise Problem("Indique el numeral en 'punto' (por ejemplo 7). Use listar_puntos para verlos.")
    for point in view["points"]:
        if point["numeral"].strip().rstrip(".") == numeral:
            return point
    available = ", ".join(point["numeral"] for point in view["points"]) or "ninguno"
    raise Problem(f"El numeral «{numeral}» no existe en este pedido. Numerales del oficio original: {available}.")


def point_groups(view, point, documents):
    """Clasifica el inventario del pedido para un numeral: oficios, relacionados a él, sin relacionar y de otros."""
    own = {}
    for entry in point["received"]:
        own.setdefault(entry["document_id"], []).append(
            {"TIPO_RELACION": entry["relation_type"], "ESTADO_VALIDACION": (entry["state"] or "").upper()})
    others = {}
    for other in view["points"]:
        if other["id"] != point["id"]:
            for entry in other["received"]:
                others.setdefault(entry["document_id"], set()).add(other["numeral"])
    grouped = {name: [] for name, _ in GROUPS}
    for entry in documents.values():
        code = entry["document_id"]  # por contenido: una copia idéntica comparte las relaciones de su original
        if entry["origen"] == "comision":
            grouped["OFICIO_DEL_PEDIDO"].append((entry, {}))
        elif code in own:
            grouped["RELACIONADO_AL_PUNTO"].append((entry, {"RELACION_CON_ESTE_PUNTO": own[code],
                                                            "TAMBIEN_RELACIONADO_CON": sorted(others.get(code, []))}))
        elif code in others:
            grouped["RELACIONADO_A_OTRO_PUNTO"].append((entry, {"RELACIONADO_CON_PUNTOS": sorted(others[code])}))
        else:
            grouped["SIN_RELACIONAR"].append((entry, {}))
    return grouped


def point_record(number, group, entry, extra):
    return {"N": number, "GRUPO": group, "ID_DOCUMENTO": entry["codigo"], "NOMBRE_ORIGINAL": entry["nombre"],
            "RUTA_ORIGINAL": entry["carpeta"], "EXTENSION": extension(entry["nombre"]).lstrip(".") or None,
            "DOCUMENTO_DE_REMISION": entry["documento"], "FECHA_RECEPCION": entry["recibido"],
            "DESCRIPCION_BREVE": entry["descripcion"], **own_data(entry), **extra,
            "TEXTO_EN_SADE": f"{entry['fragmentos']} fragmento(s), lectura {entry['lectura']}",
            "COMO_LEERLO": access_kind(entry["nombre"])}


def tool_point(ctx, session, letter, args, documents):
    """Índice documental de UN numeral: el pedido, lo que se pidió y los archivos por grupo, en tramos completos."""
    view = evaluacion.evaluation_view(ctx, letter)
    point = find_point(view, args.get("punto"))
    grouped = point_groups(view, point, documents)
    ordered = [(name, entry, extra) for name, _ in GROUPS for entry, extra in grouped[name]]
    first = number_arg(args, "desde", 1)
    if first > max(1, len(ordered)):
        raise Problem(f"El índice del numeral tiene {len(ordered)} archivo(s): use desde entre 1 y {len(ordered)}.")
    result = {"pedido": {"codigo": view["root"]["paper_code"], "numero": view["root"]["number"]}, "punto": point["numeral"]}
    if first == 1:
        root = next(entry for entry in view["letters"] if entry["root"])
        assessment = point["assessment"] or {}
        numeral = {"PUNTO": point["numeral"], "TEXTO_SOLICITADO": point["text"], "DESCRIPCION_BREVE": point["summary"],
                   "PEDIDO_TAMBIEN_EN": [{"oficio": step["paper_code"], "punto": step["numeral"], "precision": step["text"]}
                                         for step in point["requested_in"] if step["item_id"] != point["id"]],
                   "PLAZO_QUE_RIGE": point["due"], "DE_OFICIO": point["due_letter"],
                   "EVALUACION_VIGENTE": {"completitud": assessment.get("coverage"), "que_falta": assessment.get("missing")}
                   if assessment else None,
                   "PROPUESTAS_PENDIENTES": len(point["proposals"])}
        if size_of(numeral) > RESPONSE_BUDGET // 4:
            numeral["TEXTO_SOLICITADO"] = None
            numeral["AVISO"] = (f"El texto del numeral es demasiado extenso para el índice: léalo en el oficio "
                                f"{root['paper_code']} con leer_paginas.")
        header = index_header(ctx, letter, documents)
        result.update({
            "pedido": {**header["pedido"], "fecha": root["issued"].isoformat() if root.get("issued") else None},
            "oficios": header["oficios"], "numeral": numeral, "respuestas": header["respuestas"],
            "grupos": [{"grupo": name, "archivos": len(grouped[name]), "que_hacer": guide} for name, guide in GROUPS]})
    else:
        result["nota"] = "El pedido, el numeral, las respuestas y los grupos están en el primer tramo (indice_punto sin desde)."
    budget = RESPONSE_BUDGET - size_of(result) - 2000
    files, used = [], 0
    for number, (group, entry, extra) in enumerate(ordered[first - 1:], first):
        record = point_record(number, group, entry, extra)
        cost = size_of(record)
        if files and (used + cost > budget or len(files) >= INVENTORY_PAGE):
            break
        if cost > budget:
            record = {key: record[key] for key in ("N", "GRUPO", "ID_DOCUMENTO", "NOMBRE_ORIGINAL", "COMO_LEERLO")}
            record["AVISO"] = "Registro recortado por su tamaño: use obtener_documento con este código para ver sus datos."
            cost = size_of(record)
        files.append(record)
        used += cost
    last = first + len(files) - 1
    result["archivos"] = {
        "total": len(ordered), "entregados_desde": first, "entregados_hasta": last, "indice_completo": last >= len(ordered),
        "siguiente": {"herramienta": "indice_punto", "punto": point["numeral"], "desde": last + 1} if last < len(ordered) else None,
        "lista": files}
    result["como_usar"] = (
        "Este es el índice documental de SADE (INDICE_DOCUMENTAL.xlsx, hoja PUNTOS) filtrado para este numeral. Recórralo "
        "completo: mientras 'siguiente' no sea null, vuelva a llamar con ese 'desde'. Orden de revisión: 1) TODOS los "
        "RELACIONADO_AL_PUNTO, uno por uno y desde el original; 2) TODOS los SIN_RELACIONAR; 3) los RELACIONADO_A_OTRO_PUNTO "
        "que por su nombre, descripción o una búsqueda de palabras clave puedan atender este numeral. Un archivo con COPIA_DE "
        "es idéntico a ese otro: no lo abra dos veces. Ábralos con "
        "leer_paginas, leer_excel u obtener_documento aunque TEXTO_EN_SADE diga 0 fragmentos. Un archivo que no pueda "
        "abrir es «pendiente de verificación».")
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
    return {"content": content, "structuredContent": details, "isError": False}


# --- Copias en ChatGPT (tarjeta «Guardar seleccionados en Biblioteca») ------------------------------------------
WIDGET_URI = "ui://sade/copias-v4.html"  # cambie la versión al modificar la tarjeta (ChatGPT la guarda en caché)
WIDGET_MIME = "text/html;profile=mcp-app"
MAX_COPIES = 20
MAX_COPY_BYTES = 500 * 1024 * 1024  # ChatGPT admite hasta 512 MB por archivo


def copy_name(entry):
    """Nombre de la copia: el código SADE primero, para reconocerla en la Biblioteca y citarla."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", entry["nombre"] or "").strip() or "archivo"
    return f"{entry['codigo']} - {name}"


def widget_html():
    return (Path(__file__).parent / "static" / "copias.html").read_text(encoding="utf-8")


def widget_resource():
    base = evaluacion.public_base() or ""
    domains = [base] if base else []
    return {"uri": WIDGET_URI, "mimeType": WIDGET_MIME, "text": widget_html(), "_meta": {
        "ui": {"prefersBorder": True, "csp": {"connectDomains": domains, "resourceDomains": []}},
        "openai/widgetCSP": {"connect_domains": domains, "resource_domains": []},
        "openai/widgetDescription": "Lista de documentos de SADE para guardar como copia en la Biblioteca de ChatGPT."}}


def tool_copies(ctx, session, letter, args, documents):
    """Prepara la tarjeta para guardar copias de los originales (con su código SADE en el nombre) en ChatGPT."""
    codes = [str(code).strip() for code in (args.get("codigos") or []) if str(code).strip()]
    point = None
    if not codes and args.get("punto"):
        view = evaluacion.evaluation_view(ctx, letter)
        point = find_point(view, args.get("punto"))
        codes = list(dict.fromkeys(entry["file_code"] for entry in point["received"] if entry["file_code"]))
    if not codes:
        raise Problem("Indique los códigos C a conservar en 'codigos' (o un numeral en 'punto').")
    if len(codes) > MAX_COPIES:
        raise Problem(f"Elija hasta {MAX_COPIES} archivos por vez (pidió {len(codes)}).")
    canonical = {code.upper(): code for code in documents}
    files, problems = [], []
    for wanted in codes:
        code = canonical.get(wanted.upper())
        if code is None:
            problems.append(f"{wanted}: no pertenece a {'esta auditoría' if letter.paper_code[:1] == 'P' else 'este pedido'}.")
            continue
        entry = documents[code]
        path = original_path(ctx, entry["document_id"])
        if path is None:
            problems.append(f"{code}: el original no está en SADE (pendiente de verificación).")
            continue
        size = path.stat().st_size
        if size > MAX_COPY_BYTES:
            problems.append(f"{code}: pesa {size // 1048576} MB y ChatGPT no admite archivos de más de 512 MB.")
            continue
        suffix = extension(entry["nombre"])
        mime = ("application/pdf" if suffix == ".pdf" else
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if suffix in EXCEL else
                "application/octet-stream")
        files.append({"codigo": code, "nombre_original": entry["nombre"], "nombre_copia": copy_name(entry),
                      "tipo": mime, "bytes": size, "enlace": file_link(session, entry)})
    if not files:
        raise Problem("Ningún archivo se puede copiar: " + " ".join(problems))
    data = {"pedido": letter.paper_code, "punto": point["numeral"] if point else None, "archivos": files,
            "problemas": problems}
    text = (f"Se preparó la tarjeta con {len(files)} documento(s): "
            + ", ".join(f"{entry['codigo']} → «{entry['nombre_copia']}»" for entry in files)
            + ". El auditor debe pulsar «Guardar seleccionados en Biblioteca» en la tarjeta (un clic para todo el lote); la "
            "tarjeta informa por archivo «Carga aceptada», «Visible en Biblioteca» o «Error». Para usar las copias en un chat, "
            "el auditor las agrega desde la Biblioteca con «+». Cuando una copia ya esté en la conversación, léala desde ahí y no vuelva a pedirla a SADE."
            + (" Problemas: " + " ".join(problems) if problems else ""))
    return {"content": [{"type": "text", "text": text}], "structuredContent": data, "isError": False}


# --- PDF y otros por páginas ---------------------------------------------------------------------------------
def page_range(args, total, limit):
    first = number_arg(args, "desde", 1)
    last = number_arg(args, "hasta", 0)
    if last and last < first:
        raise Problem(f"Rango de páginas invertido (desde={first}, hasta={last}): «desde» debe ser menor o igual que «hasta».")
    if first > total:
        raise Problem(f"El documento tiene {total} página(s): use desde entre 1 y {total}.")
    last = min(total, last or total, first + limit - 1)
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


def long_text(entry, text, args, unit):
    """Texto continuo (Word, .txt, .csv) por tramos de caracteres, sin cortar en silencio."""
    start = number_arg(args, "desde_caracter", 1)
    if start > max(1, len(text)):
        raise Problem(f"El texto tiene {len(text)} caracteres: use desde_caracter entre 1 y {len(text)}.")
    piece = text[start - 1:start - 1 + TEXT_BUDGET]
    end = start - 1 + len(piece)
    return {"codigo": entry["codigo"], "nombre": entry["nombre"], "unidad": unit, "caracteres_totales": len(text),
            "entregado": {"desde_caracter": start, "hasta_caracter": end}, "texto": piece, "completo": end >= len(text),
            "siguiente": {"herramienta": "leer_paginas", "codigo": entry["codigo"], "desde_caracter": end + 1}
            if end < len(text) else None}


def tool_pages(ctx, session, letter, args, documents):
    entry, path = pick(ctx, letter, args, documents)
    mode = str(args.get("modo") or "texto")
    suffix = extension(entry["nombre"])
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        data = path.read_bytes()
        if len(data) > EMBED_BYTES:
            raise Problem("La imagen supera 4 MB: use obtener_documento (enlace).")
        mime = {".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}.get(suffix, "image/jpeg")
        header = {"codigo": entry["codigo"], "nombre": entry["nombre"], "entregado": "imagen completa", "completo": True,
                  "siguiente": None}
        return {"content": [{"type": "text", "text": json.dumps(header, ensure_ascii=False)},
                            {"type": "image", "data": base64.b64encode(data).decode(), "mimeType": mime}], "isError": False}
    if suffix in (".txt", ".csv"):
        return long_text(entry, path.read_text(encoding="utf-8", errors="replace"), args, "texto")
    if suffix == ".docx":
        from .extraction import docx_parts
        lines = [f"[{anchor}] {text}" for text, anchor, _, _ in docx_parts(path) if text.strip()]
        return long_text(entry, "\n".join(lines), args, "párrafos y tablas de Word")
    if suffix in EXCEL:
        raise Problem("Es un Excel: use leer_excel (hojas, rangos y búsqueda de celdas).")
    if suffix != ".pdf":
        raise Problem("Formato sin lector por páginas en SADE: use obtener_documento.")
    with pymupdf.open(path, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise Problem("El PDF está protegido con contraseña: pendiente de verificación.")
        total = len(pdf)
        if mode == "imagen":
            return pdf_images(pdf, entry, args, total)
        first, last = page_range(args, total, MAX_TEXT_PAGES)
        offset = number_arg(args, "desde_caracter", 1)
        ocr = stored_text(ctx, entry["document_id"], range(first, last + 1))
        pages, scanned, used, partial = [], [], 0, None
        for number in range(first, last + 1):
            text = pdf[number - 1].get_text().strip()
            if len(re.sub(r"\W", "", text)) >= DIGITAL_MIN:
                record = {"pagina": number, "tipo": "texto digital", "texto": text}
            elif ocr.get(number):
                record = {"pagina": number, "tipo": "texto OCR de SADE (puede tener errores)", "texto": ocr[number]}
            else:
                scanned.append(number)
                record = {"pagina": number, "tipo": "escaneada sin texto: pídala con modo=imagen", "texto": text or None}
            if number == first and offset > 1:  # continuación de una página que no cupo entera
                record["texto"] = (record["texto"] or "")[offset - 1:]
                record["desde_caracter"] = offset
            cost = size_of(record)
            if pages and used + cost > TEXT_BUDGET:
                break
            if cost > TEXT_BUDGET:  # una sola página excede el límite: se entrega por tramos de caracteres
                full = record["texto"]
                room = max(200, TEXT_BUDGET - size_of({**record, "texto": ""}))  # siempre avanza
                record["texto"] = full[:room]
                start = record.get("desde_caracter", 1)
                partial = {"pagina": number, "caracteres_de_la_pagina": start - 1 + len(full),
                           "entregado_hasta_caracter": start - 1 + len(record["texto"])}
                pages.append(record)
                break
            pages.append(record)
            used += cost
    delivered = pages[-1]["pagina"]
    if partial:
        following = {"herramienta": "leer_paginas", "codigo": entry["codigo"], "desde": delivered,
                     "desde_caracter": partial["entregado_hasta_caracter"] + 1}
    elif delivered < total:
        following = {"herramienta": "leer_paginas", "codigo": entry["codigo"], "desde": delivered + 1}
    else:
        following = None
    return {"codigo": entry["codigo"], "nombre": entry["nombre"], "total_paginas": total,
            "entregado": {"desde": first, "hasta": delivered, "pagina_incompleta": partial},
            "escaneadas_sin_texto": scanned, "documento_completo": following is None,
            "siguiente": following, "paginas": pages,
            "nota": "Las páginas escaneadas sin texto se leen con modo=imagen; cite «p. N»." if scanned else None}


def pdf_images(pdf, entry, args, total):
    first, last = page_range(args, total, MAX_IMAGE_PAGES)
    dpi = min(150, max(72, number_arg(args, "resolucion", 110)))
    images, used, shown = [], 0, first - 1
    for number in range(first, last + 1):
        data = base64.b64encode(pdf[number - 1].get_pixmap(dpi=dpi).tobytes("jpeg", jpg_quality=72)).decode()
        if images and used + len(data) > IMAGE_BUDGET:
            break
        images.append((number, data))
        used += len(data)
        shown = number
    following = {"herramienta": "leer_paginas", "codigo": entry["codigo"], "desde": shown + 1, "modo": "imagen"} if shown < total else None
    header = {"codigo": entry["codigo"], "nombre": entry["nombre"], "total_paginas": total, "resolucion_ppp": dpi,
              "entregado": {"desde": first, "hasta": shown}, "documento_completo": following is None, "siguiente": following,
              "nota": "Lea cada imagen y cite «p. N». Si una página no se lee bien, pídala sola con resolucion=150."}
    content = [{"type": "text", "text": json.dumps(header, ensure_ascii=False)}]
    for number, data in images:
        content.append({"type": "text", "text": f"Página {number}:"})
        content.append({"type": "image", "data": data, "mimeType": "image/jpeg"})
    return {"content": content, "isError": False}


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


def sheet_info(sheet):
    return {"hoja": sheet.title, "dimension": sheet.calculate_dimension() if sheet.max_row else "vacía",
            "filas": sheet.max_row, "columnas": sheet.max_column}


def sheets(path):
    book = open_book(path)
    try:
        return [sheet_info(sheet) for sheet in book.worksheets]
    finally:
        book.close()


def shown_value(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def bounds(area):
    """(col_ini, fila_ini, col_fin, fila_fin) de un rango; None en los extremos abiertos («A:Z», «5:9»)."""
    try:
        return range_boundaries(area.upper().replace("$", ""))
    except (ValueError, TypeError):
        raise Problem("Rango no válido: use la forma A1:H40 (también A:Z o 5:40).") from None


def col_name(column):
    return get_column_letter(column)


def tool_excel(ctx, session, letter, args, documents):
    entry, path = pick(ctx, letter, args, documents)
    if extension(entry["nombre"]) not in EXCEL:
        raise Problem("No es un Excel .xlsx: use leer_paginas u obtener_documento" +
                      (" (los .xls antiguos solo con obtener_documento)." if extension(entry["nombre"]) == ".xls" else "."))
    book = open_book(path)
    try:
        wanted, area = str(args.get("hoja") or "").strip(), str(args.get("rango") or "").strip()
        query = str(args.get("buscar") or "").strip()
        if wanted and wanted not in book.sheetnames:
            raise Problem(f"La hoja «{wanted}» no existe. Hojas: {', '.join(book.sheetnames)}.")
        if area and not wanted:
            raise Problem("Indique la hoja del rango (hoja=<nombre>).")
        if query:
            return excel_search(book, entry, query, wanted, area)
        if not wanted:
            return {"codigo": entry["codigo"], "nombre": entry["nombre"],
                    "hojas": [sheet_info(sheet) for sheet in book.worksheets],
                    "siguiente_paso": "Lea con hoja=<nombre> y rango (p. ej. A1:H40), o busque con buscar=<texto>."}
        return excel_range(book[wanted], entry, area)
    finally:
        book.close()


def excel_range(sheet, entry, area):
    if area:
        min_col, min_row, max_col, max_row = bounds(area)
        min_col, min_row = min_col or 1, min_row or 1
    else:
        min_col, min_row, max_col, max_row = 1, 1, None, None
    max_row = max_row or sheet.max_row or min_row
    if max_row < min_row or (max_col and max_col < min_col):
        raise Problem("Rango invertido: la celda inicial debe estar arriba y a la izquierda de la final.")
    rows, used, cells, last_row, split, exhausted = [], 0, 0, min_row - 1, None, False
    for row in sheet.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
        values = {cell.coordinate: shown_value(cell.value) for cell in row if getattr(cell, "value", None) is not None}
        number = next((cell.row for cell in row if getattr(cell, "row", None)), last_row + 1)
        cost = size_of(values)
        if rows and (used + cost > TEXT_BUDGET or cells + len(values) > MAX_CELLS):
            break
        if cost > TEXT_BUDGET or len(values) > MAX_CELLS:  # una sola fila no cabe: se entrega por tramos de columnas
            kept, size = {}, 0
            for coordinate, value in values.items():
                piece = size_of({coordinate: value})
                if kept and (size + piece > TEXT_BUDGET or len(kept) >= MAX_CELLS):
                    break
                kept[coordinate] = value if piece <= TEXT_BUDGET else f"[celda de {len(str(value))} caracteres: use obtener_documento]"
                size += piece
            next_col = range_boundaries(list(kept)[-1])[0] + 1
            split = {"fila": number, "columnas_entregadas_hasta": col_name(next_col - 1)}
            rows.append(kept)
            last_row = number
            break
        if values:
            rows.append(values)
        used += cost
        cells += len(values)
        last_row = number
    else:
        exhausted = True  # se recorrió todo lo que existe en el rango (la hoja puede terminar antes de max_row)
    end_col = max_col or sheet.max_column or min_col
    if split:
        following = {"herramienta": "leer_excel", "codigo": entry["codigo"], "hoja": sheet.title,
                     "rango": f"{col_name(next_col)}{last_row}:{col_name(end_col)}{last_row}",
                     "despues": f"luego rango {col_name(min_col)}{last_row + 1}:{col_name(end_col)}{max_row}" if last_row < max_row else None}
    elif last_row < max_row and not exhausted:
        following = {"herramienta": "leer_excel", "codigo": entry["codigo"], "hoja": sheet.title,
                     "rango": f"{col_name(min_col)}{last_row + 1}:{col_name(end_col)}{max_row}"}
    else:
        following = None
    return {"codigo": entry["codigo"], "hoja": sheet.title, "rango_pedido": area or "hoja completa",
            "rango_entregado": f"{col_name(min_col)}{min_row}:{col_name(end_col)}{max(last_row, min_row)}",
            "fila_incompleta": split, "dimension_hoja": sheet.calculate_dimension(),
            "rango_completo": following is None, "siguiente": following,
            "celdas_por_fila": rows or "Rango vacío"}


def excel_search(book, entry, query, wanted, area):
    """Busca en TODAS las columnas de la hoja o del rango; si corta por límite, dice dónde y cómo seguir."""
    needle = query.lower()
    targets = [book[wanted]] if wanted else book.worksheets
    if area:
        min_col, min_row, max_col, max_row = bounds(area)
        min_col, min_row = min_col or 1, min_row or 1
    else:
        min_col, min_row, max_col, max_row = 1, 1, None, None
    found, examined, scanned, used, stop = [], 0, [], 0, None
    for index, sheet in enumerate(targets):
        last_row = (min_row if area else 1) - 1
        start = min_row if area else 1
        end = max_row if area else None
        for row in sheet.iter_rows(min_row=start, max_row=end, min_col=min_col if area else 1, max_col=max_col if area else None):
            for cell in row:
                value = getattr(cell, "value", None)
                if value is None:
                    continue
                examined += 1
                if needle in str(value).lower():
                    shown = shown_value(value)
                    if isinstance(shown, str) and len(shown) > 500:
                        shown = shown[:500] + f"… [{len(str(value))} caracteres: lea la celda con rango]"
                    record = {"hoja": sheet.title, "celda": cell.coordinate, "valor": shown}
                    found.append(record)
                    used += size_of(record)
            row_number = next((cell.row for cell in row if getattr(cell, "row", None)), last_row + 1)
            last_row = row_number
            if len(found) >= MAX_MATCHES or examined >= MAX_SEARCH_CELLS or used > TEXT_BUDGET:
                stop = (index, sheet, row_number)
                break
        if stop:
            break
        scanned.append({"hoja": sheet.title, "completa": True, "examinado": (
            f"{col_name(min_col if area else 1)}{start}:{col_name(max_col) if area and max_col else 'XFD'}{end or sheet.max_row or start}")})
    following = None
    if stop:
        index, sheet, row_number = stop
        col_a, col_b = (min_col, max_col) if area else (1, None)
        sheet_end = (max_row if area else None) or sheet.max_row or row_number
        scanned.append({"hoja": sheet.title, "examinado": f"{col_name(col_a)}{min_row if area else 1}:"
                        f"{col_name(col_b) if col_b else 'XFD'}{row_number}", "completa": row_number >= sheet_end})
        pending = [] if wanted else [other.title for other in targets[index + 1:]]
        if row_number < sheet_end:
            following = {"herramienta": "leer_excel", "codigo": entry["codigo"], "buscar": query, "hoja": sheet.title,
                         "rango": f"{col_name(col_a)}{row_number + 1}:{col_name(col_b or 16384)}{sheet_end}",
                         "hojas_sin_examinar": pending}
        elif pending:
            following = {"herramienta": "leer_excel", "codigo": entry["codigo"], "buscar": query,
                         "hojas_sin_examinar": pending, "como": "busque en cada hoja pendiente con hoja=<nombre>"}
    complete = following is None
    return {"codigo": entry["codigo"], "buscar": query, "ambito": (f"hoja «{wanted}»" if wanted else "todas las hojas")
            + (f", rango {area}" if area else ", todas las columnas y filas"),
            "examinado": scanned, "celdas_con_valor_examinadas": examined, "busqueda_completa": complete,
            "siguiente": following,
            "encontradas": found if found else ("Sin coincidencias" if complete else
                                                 "Sin coincidencias hasta aquí: la búsqueda no terminó; siga con 'siguiente'")}
