"""Expediente organizado e índice documental para consulta asistida (IA).

El índice (formato del 16/12/2026) sirve para la trazabilidad y para que una IA elija qué leer: CORRESPONDENCIA, PUNTOS,
DOCUMENTOS y RELACIONES se cruzan por código C e ID_PUNTO (C1.1.2#7); lo técnico va aparte, en REGISTRO_TECNICO.
RUTA_EN_EL_EXPEDIENTE apunta al archivo dentro del ZIP del expediente, ordenado por código C:

    C1_EMITIDOS/PARTE_1_ESTUDIO_PREVIO/C1.1.2 - OFICIO 002-2026/C1.1.2.1 - cargo.pdf
    C2_RECIBIDOS/PARTE_2_AUDITORIA/C2.2.1 - OFICIO 045-2026/C2.2.1.3 - anexos.zip
    C2_RECIBIDOS/.../C2.2.1.3 - anexos.zip (contenido)/carpeta/archivo.pdf
    ENTREGABLES/1 PLANEAMIENTO - Estudio Previo EP-01/estudio.pdf
"""

import os
import re
import tempfile
import zipfile
from collections import defaultdict
from pathlib import PurePosixPath

from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import models as m, partes
from .papers import code_sort_key
from .storage import LocalStorage

PART_FOLDERS = {1: "PARTE_1_ESTUDIO_PREVIO", 2: "PARTE_2_AUDITORIA"}
DIRECTION_FOLDERS = {"emitida": "C1_EMITIDOS", "recibida": "C2_RECIBIDOS"}
UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
INDEX_NAME = "INDICE_DOCUMENTAL.xlsx"
README = """ÍNDICE DOCUMENTAL · SADE (Sistema de Auditoría de Desempeño)

Cómo ubicar la información para responder una pregunta de auditoría:
1. PUNTOS: busque en RESUMEN y TEXTO_SOLICITADO qué puntos de los oficios se relacionan con la pregunta (ID_PUNTO).
2. DOCUMENTOS: filtre ATIENDE_PUNTOS por esos ID_PUNTO. Lea la DESCRIPCION y el PERIODO_QUE_CUBRE para elegir los que sirven.
   En RELACIONES, QUE_CUBRE y COMENTARIO explican qué parte del punto atiende cada archivo y por qué.
3. DOCUMENTOS: revise también las descripciones de los demás archivos: uno que atiende otro punto, o ninguno, puede servir.
4. Abra solo los archivos elegidos. La DESCRIPCION orienta, pero no es evidencia: la respuesta se sustenta con el original.
5. Si ningún punto ni documento trata una parte de la pregunta, infórmelo como información que falta.

CONSIDERAR_EN_ANALISIS (sugerencia automática):
   SÍ = atiende lo pedido en los puntos indicados. COMPLEMENTARIO = lo sustenta o lo menciona.
   REVISAR = aún sin punto; decida por la descripción. CONTEXTO = oficios y cartas de remisión.
   NO = copia idéntica de otro archivo: use el que se indica.
ESTADO_VALIDACION: CONFIRMADA = la revisó el auditor. PROPUESTA = la sugirió la IA y falta revisarla.
Una celda vacía en fecha, número, emisor o periodo significa que el dato no se conoce, no que no exista.

Hojas: CORRESPONDENCIA (oficios emitidos y recibidos, a qué responde cada uno y plazos), PUNTOS (qué se pidió),
DOCUMENTOS (qué es cada archivo), RELACIONES (qué archivo atiende qué punto) y REGISTRO_TECNICO (ruta y huella digital).

Códigos: C1.<parte>.<n> documento emitido; C2.<parte>.<n> documento recibido; <código>.<m> sus archivos.
ID_PUNTO = <código del oficio>#<numeral>; por ejemplo, C1.1.2#7 es el punto 7 del oficio C1.1.2.
Parte 1 = Planeamiento (Estudio Previo); Parte 2 = Planificación, Ejecución y Elaboración de Informe.
En el expediente ZIP, RUTA_EN_EL_EXPEDIENTE (REGISTRO_TECNICO) ubica cada archivo; el contenido de un comprimido está en la
carpeta "<código> - <nombre> (contenido)".
Contiene información reservada de la auditoría: no la comparta fuera de la comisión.
"""


RELATION_TEXT = {"reitera": "reitera", "concede_ampliacion": "amplía su plazo", "referencia": "antecedente",
                 "solicita_ampliacion": "solicita ampliación", "complementa": "complementa", "adjunta": "adjunta"}


def relation_text(code, kind):
    """Código del documento relacionado; si no es una respuesta, con el tipo de relación entre paréntesis."""
    return code if kind == "responde" or not code else f"{code} ({RELATION_TEXT.get(kind, kind)})"


def clean(value, limit=90):
    text = UNSAFE.sub(" ", str(value or "")).strip(" .")
    return re.sub(r"\s+", " ", text)[:limit].strip(" .") or "sin_nombre"


def iso(value):
    if not value:
        return None
    return value.isoformat(sep=" ", timespec="seconds") if hasattr(value, "hour") else value.isoformat()


class Layout:
    """Calcula rutas organizadas únicas y reúne todo lo necesario para el índice y el ZIP."""

    def __init__(self, ctx):
        self.ctx = ctx
        query = lambda model: list(ctx.db.scalars(ctx.query(model)))  # noqa: E731
        self.audit = ctx.db.get(m.Audit, ctx.audit_id)
        self.letters = {letter.id: letter for letter in query(m.Correspondence) if not letter.annulled}
        self.documents = {document.id: document for document in query(m.Document)}
        self.packages = {package.id: package for package in query(m.Package)}
        self.requests = {request.id: request for request in query(m.Request) if request.letter_id in self.letters}
        self.items = {item.id: item for item in query(m.Item) if item.request_id in self.requests}
        self.milestones = query(m.Milestone)
        versions = {}
        for version in sorted(query(m.Version), key=lambda version: version.number):
            versions[version.document_id] = version
        self.versions = versions
        self.occurrences = [occurrence for occurrence in query(m.Occurrence) if not occurrence.annulled
                            and (occurrence.letter_id is None or occurrence.letter_id in self.letters)]
        self.links = defaultdict(list)
        for link in query(m.CorrespondenceLink):
            if link.source_id in self.letters and link.target_id in self.letters:
                self.links[link.source_id].append(link)
        self.used, self.paths, self.ids = set(), {}, {}
        self._build()

    def unique(self, path):
        candidate, number = path, 2
        while candidate.lower() in self.used:
            stem, suffix = PurePosixPath(path).stem, PurePosixPath(path).suffix
            candidate = str(PurePosixPath(path).with_name(f"{stem} ({number}){suffix}"))
            number += 1
        self.used.add(candidate.lower())
        return candidate

    def letter_folder(self, letter):
        label = " ".join(filter(None, [letter.kind, letter.number])) or letter.subject
        return f"{DIRECTION_FOLDERS[letter.direction]}/{PART_FOLDERS[letter.part or 1]}/{clean(letter.paper_code, 20)} - {clean(label, 70)}"

    def _build(self):
        deliverables = {}
        for milestone in self.milestones:
            label = f"{m.STAGES.index(milestone.stage)} {m.STAGE_LABELS[milestone.stage].upper()} - {milestone.deliverable} {milestone.number or ''}"
            for document_id in (milestone.document_id, milestone.notification_document_id):
                if document_id:
                    deliverables[document_id] = f"ENTREGABLES/{clean(label)}"
        tops = {}
        ordered = sorted(self.occurrences, key=lambda occ: (occ.package_id is not None, code_sort_key(occ.paper_code),
                                                             occ.legacy_code or "", occ.path))
        for occurrence in ordered:
            document = self.documents[occurrence.document_id]
            name = clean(PurePosixPath(occurrence.path.replace("\\", "/")).name or document.name, 120)
            package = self.packages.get(occurrence.package_id)
            parent = tops.get(package.document_id) if package and package.document_id else None
            if parent:
                inner = "/".join(clean(piece, 80) for piece in occurrence.path.replace("\\", "/").split("/") if piece not in ("", ".", ".."))
                path = f"{PurePosixPath(parent).parent}/{PurePosixPath(parent).name} (contenido)/{inner}"
            elif occurrence.letter_id and occurrence.paper_code:
                path = f"{self.letter_folder(self.letters[occurrence.letter_id])}/{occurrence.paper_code} - {name}"
            elif occurrence.document_id in deliverables:
                path = f"{deliverables[occurrence.document_id]}/{name}"
            elif document.id in self.versions:
                path = f"OTROS_DOCUMENTOS/{clean(document.group)}/{name}"
            else:
                path = None  # Registro histórico sin original: conserva su ruta del índice anterior.
            if path:
                path = self.unique(path)
                self.paths[occurrence.id] = path
                if not occurrence.package_id:
                    tops.setdefault(occurrence.document_id, path)
            self.ids[occurrence.id] = occurrence.paper_code or occurrence.legacy_code or document.code or f"SADE-{document.id[:8]}"
        self.document_ids = {}
        for occurrence in ordered:
            self.document_ids.setdefault(occurrence.document_id, self.ids.get(occurrence.id))


def point_id(letter, item):
    """Clave del punto en todo el índice: <código del oficio>#<numeral> (C1.1.2#7)."""
    return f"{letter.paper_code}#{item.numeral}"


LETTER_TYPE_TEXT = {"requerimiento": "Requerimiento", "ampliacion": "Ampliación de plazo", "comunicacion": "Comunicación",
                    "acreditacion": "Acreditación de la comisión"}
DEADLINE_TEXT = {"sin_notificar": "Sin notificar", "vencido": "Vencido", "vigente": "Vigente",
                 "ampliacion_pedida": "Ampliación pedida, por responder"}
STATUS_TEXT = {"sin_documentos": "SIN DOCUMENTOS", "propuestas_sin_confirmar": "CON PROPUESTAS SIN CONFIRMAR",
               "con_documentos": "CON DOCUMENTOS CONFIRMADOS"}
ANSWER_TYPES = ("DIRECTA", "PARCIAL")  # atienden lo pedido; las demás solo lo sustentan o lo mencionan


def consideration(direction, main, copy_of, types, described):
    """Sugerencia para la IA: si debe considerar el archivo. No reemplaza la lectura de su descripción."""
    if copy_of:
        return f"NO: copia idéntica de {copy_of}"
    if direction == "emitida":
        return "CONTEXTO: oficio de la comisión" if main else "CONTEXTO: cargo o anexo de un oficio de la comisión"
    if any(kind in ANSWER_TYPES for kind in types):
        return "SÍ: atiende los puntos indicados"
    if types:
        return "COMPLEMENTARIO: sustenta o menciona los puntos indicados"
    if main:
        return "CONTEXTO: documento de remisión de la entidad"
    if not described:
        return "REVISAR: sin punto ni descripción"
    return "REVISAR: sin punto; decidir por la descripción" if direction else "SEGÚN LA PREGUNTA: no responde a un oficio"


class Relations:
    """Relaciones vigentes entre archivos y puntos (sin las rechazadas ni las de oficios anulados)."""

    def __init__(self, ctx, layout):
        self.rows, self.by_document = [], defaultdict(list)
        for relation in ctx.db.scalars(ctx.query(m.Evidence).order_by(m.Evidence.created, m.Evidence.id)):
            if relation.state == "rechazada" or relation.request_id not in layout.requests:
                continue
            if relation.document_id not in layout.document_ids:
                continue  # el archivo fue retirado o su documento, anulado
            item = layout.items.get(relation.item_id)
            letter = layout.letters[layout.requests[relation.request_id].letter_id]
            self.rows.append((relation, letter, item))
            if item:
                self.by_document[relation.document_id].append((relation, point_id(letter, item)))


def document_rows(layout, relations):
    """DOCUMENTOS (para elegir qué leer) y REGISTRO_TECNICO (para ubicar el archivo y probar su integridad)."""
    rows, technical = [], []
    by_id = {occurrence.id: occurrence for occurrence in layout.occurrences}
    for occurrence in sorted(layout.occurrences, key=lambda occ: (code_sort_key(layout.ids.get(occ.id)), occ.path)):
        document = layout.documents[occurrence.document_id]
        letter = layout.letters.get(occurrence.letter_id)
        package = layout.packages.get(occurrence.package_id)
        code, main = layout.ids[occurrence.id], bool(letter) and occurrence.seq == 0
        first = layout.document_ids.get(document.id)
        copy_of = first if first != code and document.sha256 else None
        linked = relations.by_document.get(document.id, [])
        # El oficio o la carta misma usa los datos de la comunicación; un anexo, solo los suyos (nunca los del oficio).
        own = ((letter.kind, letter.number, iso(letter.issued),
                letter.entity if letter.direction == "recibida" else "Comisión auditora", letter.subject) if main else
               (document.kind, document.doc_number, iso(document.doc_date), document.issuer, None))
        description = document.description or own[4]
        folder = str(PurePosixPath(occurrence.path.replace("\\", "/")).parent)
        complements = by_id.get(occurrence.complements_id)
        rows.append([
            code, letter.paper_code if letter and not main else None, document.name, folder if folder not in (".", "/") else None,
            *own[:4], document.period, description or "FALTA DESCRIPCIÓN",
            cell([f"{point} ({relation.relation_type or 'SIN TIPO'}, {relation.state.upper()})" for relation, point in linked]),
            consideration(letter.direction if letter else None, main, copy_of,
                          [relation.relation_type for relation, _ in linked], bool(description)),
            copy_of, layout.ids.get(complements.id) if complements else None,
            layout.document_ids.get(package.document_id) if package else None, occurrence.observation])
        path = layout.paths.get(occurrence.id)
        technical.append([code, path or occurrence.organized_path, document.sha256, document.size, iso(document.created),
                          "ORIGINAL NO DISPONIBLE" if document.id not in layout.versions else document.status.upper()])
    return rows, technical


def correspondence_rows(ctx, layout, views):
    from .workflow import audit_calendar, late_business_days

    receipts, items, files = defaultdict(list), defaultdict(int), defaultdict(int)
    for receipt in ctx.db.scalars(ctx.query(m.Receipt).order_by(m.Receipt.received.nulls_last())):
        receipts[receipt.letter_id].append(receipt)
    for item in layout.items.values():
        items[layout.requests[item.request_id].letter_id] += 1
    for occurrence in layout.occurrences:
        if occurrence.letter_id and occurrence.paper_code:
            files[occurrence.letter_id] += 1
    holidays, _ = audit_calendar(ctx)
    rows = []
    for letter in sorted(layout.letters.values(), key=lambda letter: (letter.direction, code_sort_key(letter.paper_code))):
        view = views.get(letter.id) or {}
        received = [receipt.received for receipt in receipts[letter.id] if receipt.received]
        late = []
        for link in layout.links[letter.id]:
            answered = views.get(link.target_id)
            if letter.direction == "recibida" and link.kind == "responde" and answered and received:
                days = late_business_days(answered["due"], min(received), holidays)
                if days:
                    late.append(f"{days} (respecto de {layout.letters[link.target_id].paper_code})")
        related = [relation_text(layout.letters[link.target_id].paper_code, link.kind) for link in layout.links[letter.id]]
        kind = letter.letter_type_other if letter.letter_type == "otro" else LETTER_TYPE_TEXT.get(letter.letter_type)
        rows.append([
            letter.paper_code, "EMITIDO" if letter.direction == "emitida" else "RECIBIDO", letter.part, letter.kind, kind,
            letter.number, iso(letter.issued), letter.entity, letter.unit,
            " - ".join(filter(None, [letter.recipient_name, letter.recipient_role])) or None, letter.subject,
            ", ".join(filter(None, related)) or None, iso((view.get("notification") or {}).get("effective")),
            iso(view.get("due")), DEADLINE_TEXT.get(view.get("deadline")),
            ", ".join(iso(value) for value in received) or None,
            ", ".join(dict.fromkeys(receipt.channel for receipt in receipts[letter.id] if receipt.channel)) or None,
            ", ".join(dict.fromkeys(code for receipt in receipts[letter.id] for code in receipt.sgd_codes)) or None,
            "; ".join(late) or None, items[letter.id] or None, files[letter.id], letter.comment or None])
    return rows


DOCUMENT_HEADERS = ["ID_DOCUMENTO", "OFICIO_DE_REMISION", "NOMBRE_ORIGINAL", "CARPETA_ORIGINAL", "TIPO_DOCUMENTO",
                    "NUMERO_DOCUMENTO", "FECHA_DOCUMENTO", "EMISOR", "PERIODO_QUE_CUBRE", "DESCRIPCION", "ATIENDE_PUNTOS",
                    "CONSIDERAR_EN_ANALISIS", "COPIA_DE", "COMPLEMENTA_A", "CONTENIDO_EN", "OBSERVACION"]
RELATION_HEADERS = ["ID_PUNTO", "RESUMEN_DEL_PUNTO", "ID_DOCUMENTO", "TIPO_RELACION", "QUE_CUBRE", "COMENTARIO", "CONFIANZA",
                    "ESTADO_VALIDACION", "PROPUESTA_POR"]
CORRESPONDENCE_HEADERS = ["CODIGO", "TIPO", "PARTE", "CLASE_DOCUMENTO", "TIPO_DE_OFICIO", "NUMERO", "FECHA", "ENTIDAD",
                          "DEPENDENCIA", "DESTINATARIO", "ASUNTO", "RELACIONADO_CON", "FECHA_NOTIFICACION", "VENCE",
                          "ESTADO_DEL_PLAZO", "FECHA_RECEPCION", "MEDIO_RECEPCION", "CODIGOS_SGD", "DIAS_HABILES_FUERA_DE_PLAZO",
                          "NUMERO_DE_PUNTOS", "NUMERO_DE_ARCHIVOS", "COMENTARIO"]
TECHNICAL_HEADERS = ["ID_DOCUMENTO", "RUTA_EN_EL_EXPEDIENTE", "HUELLA_SHA256", "TAMANO_BYTES", "FECHA_DE_CARGA", "LECTURA_DE_TEXTO"]


def index_sheets(ctx, layout=None):
    """Hojas del índice: LEEME, CORRESPONDENCIA, PUNTOS, DOCUMENTOS, RELACIONES y REGISTRO_TECNICO."""
    from .workflow import request_views

    layout = layout or Layout(ctx)
    relations = Relations(ctx, layout)
    views = {view["letter_id"]: view for view in request_views(ctx, layout.requests.values())}
    documents, technical = document_rows(layout, relations)
    relation_rows = [
        [point_id(letter, item) if item else f"{letter.paper_code} (sin punto)", item.description if item else None,
         layout.document_ids[relation.document_id], relation.relation_type or "SIN TIPO", relation.covers,
         relation.justification or None, relation.confidence, relation.state.upper(),
         "IA" if relation.source == "ia" else "Auditor"]
        for relation, letter, item in sorted(relations.rows, key=lambda row: (
            code_sort_key(row[1].paper_code), row[2] is None, row[2].position if row[2] else 0,
            code_sort_key(layout.document_ids[row[0].document_id])))]
    guide = [[f"Auditoría {layout.audit.code} · {layout.audit.entity} · Etapa: {m.STAGE_LABELS[layout.audit.stage]}"]]
    return [("LEEME", ["GUIA"], guide + [[line] for line in README.splitlines()]),
            ("CORRESPONDENCIA", CORRESPONDENCE_HEADERS, correspondence_rows(ctx, layout, views)),
            ("PUNTOS", POINT_HEADERS, point_rows(ctx, layout)),
            ("DOCUMENTOS", DOCUMENT_HEADERS, documents),
            ("RELACIONES", RELATION_HEADERS, relation_rows),
            ("REGISTRO_TECNICO", TECHNICAL_HEADERS, technical)]


POINT_HEADERS = ["ID_PUNTO", "ID_PEDIDO", "NUMERO_OFICIO", "FECHA_OFICIO", "PUNTO", "RESUMEN", "TEXTO_SOLICITADO", "REITERA_A",
                 "REITERADO_EN", "PLAZO_QUE_RIGE", "RESPUESTAS_AL_PEDIDO", "ARCHIVOS_RELACIONADOS", "ESTADO_DE_LO_RECIBIDO",
                 "ARCHIVOS_DEL_PEDIDO_SIN_RELACIONAR", "ARCHIVOS_DE_OTROS_PUNTOS", "EVALUACION_VIGENTE", "QUE_FALTA",
                 "LIMITACIONES", "CONSULTA_MCP"]
CELL_LIMIT = 32_000  # Excel admite 32 767 caracteres por celda


def cell(values, separator="; "):
    text = separator.join(values)
    if len(text) <= CELL_LIMIT:
        return text or None
    return text[:CELL_LIMIT].rsplit(separator, 1)[0] + f"{separator}… (lista completa en RELACIONES)"


def point_rows(ctx, layout):
    """Una fila por punto de cada oficio. Lo recibido se resume en el punto original; el de un reiterativo remite a él."""
    from . import cadena, evaluacion, mcp_archivos

    rows, done = [], set()
    with_points = {layout.requests[item.request_id].letter_id for item in layout.items.values()}
    ordered = sorted(layout.letters.values(), key=lambda letter: code_sort_key(letter.paper_code))
    roots = [letter for letter in ordered if letter.direction == "emitida" and letter.id in with_points
             and not cadena.reiterated_letters(ctx, letter.id)]
    for root in roots:
        view = evaluacion.evaluation_view(ctx, root)
        documents = {entry["codigo"]: entry for entry in evaluacion.chain_documents(ctx, cadena.chain_letters(ctx, root))}
        answers = sorted({entry["documento"] for entry in documents.values() if entry["origen"] == "entidad"}, key=code_sort_key)
        for point in view["points"]:
            grouped = mcp_archivos.point_groups(view, point, documents)
            counted = {name: sum(1 for entry, _ in entries if not entry["copia_de"]) for name, entries in grouped.items()}
            related = []
            for entry, extra in grouped["RELACIONADO_AL_PUNTO"]:
                if entry["copia_de"]:
                    continue
                relation = extra["RELACION_CON_ESTE_PUNTO"][0]
                related.append(f"{entry['codigo']} ({relation['TIPO_RELACION'] or 'SIN TIPO'}, {relation['ESTADO_VALIDACION']})")
            repeated = [step for step in point["requested_in"] if step["item_id"] != point["id"]]
            assessment = point["assessment"] or {}
            done.add(point["id"])
            key = f"{root.paper_code}#{point['numeral']}"
            rows.append([
                key, root.paper_code, root.number, iso(root.issued), point["numeral"], point["summary"], point["text"], None,
                ", ".join(f"{step['paper_code']}#{step['numeral']}" for step in repeated) or None,
                point["due"] if isinstance(point["due"], str) else iso(point["due"]),
                ", ".join(answers) or None, cell(related), STATUS_TEXT.get(point["status"]),
                counted["SIN_RELACIONAR"], counted["RELACIONADO_A_OTRO_PUNTO"],
                assessment.get("coverage"), assessment.get("missing") or None, assessment.get("limitations") or None,
                f"indice_punto pedido={root.paper_code} punto={point['numeral']}"])
            for step in repeated:
                done.add(step["item_id"])
                letter = layout.letters[step["letter_id"]]
                rows.append([f"{step['paper_code']}#{step['numeral']}", letter.paper_code, letter.number, iso(letter.issued),
                             step["numeral"], layout.items[step["item_id"]].description, step["text"], key, None, None, None,
                             None, f"VER {key}", *[None] * 6])
    for item in layout.items.values():  # punto de un reiterativo que aún no se empareja con el original
        if item.id not in done:
            letter = layout.letters[layout.requests[item.request_id].letter_id]
            rows.append([point_id(letter, item), letter.paper_code, letter.number, iso(letter.issued), item.numeral, item.description,
                         item.text, "PENDIENTE DE EMPAREJAR", *[None] * 11])
    for request in layout.requests.values():
        if request.letter_id not in with_points:
            letter = layout.letters[request.letter_id]
            rows.append([letter.paper_code, letter.paper_code, letter.number, iso(letter.issued), None,
                         "Oficio sin puntos registrados", letter.subject, *[None] * 12])
    return sorted(rows, key=lambda row: (code_sort_key(row[1]),))  # estable: conserva el orden de los puntos


PARTS_README = (
    "Estos PDF pesan más de 200 MB. Para que una IA pueda leerlos, se incluyen divididos por rangos de páginas.\n"
    "El original completo se conserva sin cambios en SADE con su código C y su huella (SHA-256); el índice cita al original.\n\n")


def package(ctx):
    """ZIP del expediente: índice, guía y originales en carpetas por código C."""
    from .documents import workbook

    layout = Layout(ctx)
    storage = LocalStorage()
    handle, name = tempfile.mkstemp(prefix="expediente-", suffix=".zip")
    os.close(handle)
    missing, split = [], []
    try:
        with zipfile.ZipFile(name, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            archive.writestr(INDEX_NAME, workbook("indice", index_sheets(ctx, layout)).body)
            archive.writestr("LEEME.txt", README)
            for occurrence in layout.occurrences:
                path = layout.paths.get(occurrence.id)
                version = layout.versions.get(occurrence.document_id)
                if not path:
                    continue
                source = storage.path(version.storage_key) if version and version.provider == "local" else None
                if source is None or not source.is_file():
                    missing.append(path)
                    continue
                document = layout.documents[occurrence.document_id]
                ready = partes.ensure(version, wait=True) if partes.needs_parts(document) else None
                if ready:  # PDF grande: van sus partes para lectura; el original queda en SADE como evidencia
                    count = len(ready["parts"])
                    names = []
                    for part in ready["parts"]:
                        inner = f"{PurePosixPath(path).parent}/{partes.part_name(PurePosixPath(path).name, part, count)}"
                        archive.write(partes.folder_for(version) / part["file"], inner)
                        names.append(f"   - {PurePosixPath(inner).name} (páginas {part['first']} a {part['last']})")
                    split.append(f"{path}\n   Original: {ready['pages']} páginas, {round(document.size / 1048576)} MB, "
                                 f"SHA-256 {document.sha256}\n" + "\n".join(names))
                    continue
                archive.write(source, path)
            if split:
                archive.writestr("PARTES_PARA_LECTURA.txt", PARTS_README + "\n\n".join(split) + "\n")
            if missing:
                archive.writestr("ARCHIVOS_NO_DISPONIBLES.txt", "\n".join(missing))
    except Exception:
        os.unlink(name)
        raise
    return FileResponse(name, media_type="application/zip", filename=f"expediente_{layout.audit.code}.zip",
                        headers={"Cache-Control": "no-store"}, background=BackgroundTask(os.unlink, name))
