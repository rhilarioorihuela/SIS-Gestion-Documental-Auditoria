"""Expediente organizado e índice documental para consulta asistida (IA).

El índice conserva las cinco hojas y cabeceras del INDICE_DOCUMENTAL histórico y agrega CORRESPONDENCIA y LEEME.
RUTA_ORGANIZADA apunta al archivo dentro del ZIP del expediente, ordenado por código C:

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
README = """EXPEDIENTE DOCUMENTAL ORGANIZADO · SADE (Sistema de Auditoría de Desempeño)

Cómo localizar la información necesaria para responder una pregunta de auditoría:
1. REQUERIMIENTOS: ubique el oficio (ID_DOCUMENTO_REQUERIMIENTO = código C1) y el numeral (PUNTO).
2. RELACIONES: filtre por ID_REQUERIMIENTO y PUNTO para obtener los ID_DOCUMENTO que lo atienden.
   ESTADO_VALIDACION indica si la relación fue confirmada por la comisión o solo importada/propuesta.
3. DOCUMENTOS: con el ID_DOCUMENTO obtenga RUTA_ORGANIZADA, que es la ruta del archivo dentro de este expediente.
   Lea únicamente esos archivos. ESTADO HISTORICO indica que el original aún no está en el expediente.
   PUNTOS reúne lo anterior por numeral: una fila por punto de cada pedido (oficio original y reiterativos) con lo
   pedido, el plazo, las respuestas, los archivos relacionados con el punto, los del pedido aún sin relacionar y los
   relacionados con otros puntos. Para evaluar un punto revise todos sus relacionados, luego los sin relacionar y,
   si pueden atenderlo, los de otros puntos.
4. CORRESPONDENCIA: relación completa de códigos C1 (emitidos) y C2 (recibidos) y sus archivos. RELACIONADO_CON indica
   a qué documento responde cada uno y, entre paréntesis, si lo reitera, le amplía el plazo o lo cita como antecedente.

Códigos C: C1.<parte>.<n> documento emitido; C2.<parte>.<n> documento recibido; <código>.<m> sus archivos.
Parte 1 = Planeamiento (Estudio Previo); Parte 2 = Planificación, Ejecución y Elaboración de Informe.
Los contenidos de archivos comprimidos se encuentran en la carpeta "<código> - <nombre> (contenido)".
El expediente contiene información reservada de la auditoría: no lo comparta fuera de la comisión.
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
        self.runs = {run.id: run for run in query(m.ProcessingRun)}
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

    def request_code(self, request):
        letter = self.letters[request.letter_id]
        return request.legacy_code or f"REQ-{letter.paper_code or request.id[:8]}"


def index_sheets(ctx, layout=None):
    from .imports import HEADERS

    layout = layout or Layout(ctx)
    columns = {name: value.split() for name, value in HEADERS.items()}
    runs, packages, documents = layout.runs, layout.packages, layout.documents
    sheets = {"PROCESAMIENTOS": [
        [run.code, iso(run.started), iso(run.finished), run.kind, run.origin_code, run.rules_version,
         run.counts.get("NUMERO_PAQUETES"), run.counts.get("NUMERO_DOCUMENTOS"), run.counts.get("NUMERO_PROCESADOS"),
         run.counts.get("NUMERO_REVISAR"), run.status, run.backup_location, run.summary]
        for run in sorted(runs.values(), key=lambda run: run.code)]}
    package_codes = {}
    for occurrence in layout.occurrences:
        if not occurrence.package_id and occurrence.id in layout.ids:
            for package in packages.values():
                if package.document_id == occurrence.document_id:
                    package_codes.setdefault(package.id, layout.ids[occurrence.id])
    sheets["PAQUETES"] = [
        [package.code or package_codes.get(package.id) or f"SADE-{package.id[:8]}",
         runs[package.run_id].code if package.run_id in runs else None, iso(package.created),
         package.kind or ("ARCHIVO_COMPRIMIDO" if package.document_id else None),
         package.name or (documents[package.document_id].name if package.document_id in documents else None),
         package.source_path, package.sha256 or (documents[package.document_id].sha256 if package.document_id in documents else None),
         None, None, None, package.legacy_status, package.observation]
        for package in sorted(packages.values(), key=lambda package: (package.code or package_codes.get(package.id) or "~", package.created))]
    rows = []
    for occurrence in sorted(layout.occurrences, key=lambda occ: (code_sort_key(layout.ids.get(occ.id)), occ.path)):
        document = documents[occurrence.document_id]
        letter = layout.letters.get(occurrence.letter_id)
        package = packages.get(occurrence.package_id)
        path = layout.paths.get(occurrence.id)
        code = layout.ids[occurrence.id]
        rows.append([
            code, (package.code or package_codes.get(package.id)) if package else None,
            runs[package.run_id].code if package and package.run_id in runs else None,
            iso(document.created), document.group, document.kind or (letter.kind if letter else None),
            iso(document.doc_date) or (iso(letter.issued) if letter else None),
            document.doc_number or (letter.number if letter else None),
            document.issuer or ((letter.entity if letter.direction == "recibida" else "Comisión auditora") if letter else None),
            layout.document_ids.get(document.parent_id), document.name, occurrence.path, None,
            PurePosixPath(path).name if path else None, path or occurrence.organized_path,
            document.description or (letter.subject if letter else None), document.sha256, document.size,
            document.name.rsplit(".", 1)[-1].lower() if "." in document.name else None,
            occurrence.legacy_status or ("HISTORICO" if document.status == "historico" else document.status.upper()),
            layout.document_ids.get(document.id) if layout.document_ids.get(document.id) != code and document.sha256 else None,
            occurrence.observation])
    sheets["DOCUMENTOS"] = rows
    rows = []
    with_items = set()
    for item in sorted(layout.items.values(), key=lambda item: (code_sort_key(layout.letters[layout.requests[item.request_id].letter_id].paper_code), item.position)):
        request = layout.requests[item.request_id]
        letter = layout.letters[request.letter_id]
        with_items.add(request.id)
        rows.append([layout.request_code(request), letter.paper_code, letter.number, iso(letter.issued), item.numeral,
                     item.text, item.description, item.legacy_status, None])
    for request in layout.requests.values():
        if request.id not in with_items:
            letter = layout.letters[request.letter_id]
            rows.append([layout.request_code(request), letter.paper_code, letter.number, iso(letter.issued), None,
                         letter.subject, None, None, "Oficio sin numerales registrados."])
    sheets["REQUERIMIENTOS"] = rows
    sheets["RELACIONES"] = [
        [relation.legacy_code or f"SADE-{relation.id[:8]}", layout.document_ids.get(relation.document_id) or documents[relation.document_id].code,
         layout.request_code(layout.requests[relation.request_id]), layout.items[relation.item_id].numeral if relation.item_id in layout.items else None,
         relation.legacy_type or relation.relation_type, relation.justification, relation.confidence,
         relation.legacy_state if relation.state == "importada" else relation.state.upper()]
        for relation in ctx.db.scalars(ctx.query(m.Evidence).order_by(m.Evidence.legacy_code.nulls_last(), m.Evidence.created))
        if relation.request_id in layout.requests]
    correspondence = []
    files = defaultdict(list)
    for occurrence in layout.occurrences:
        if occurrence.letter_id and occurrence.paper_code:
            files[occurrence.letter_id].append(occurrence.paper_code)
    for letter in sorted(layout.letters.values(), key=lambda letter: (letter.direction, code_sort_key(letter.paper_code))):
        answers = [relation_text(layout.letters[link.target_id].paper_code, link.kind) for link in layout.links[letter.id]]
        correspondence.append([
            letter.paper_code, "EMITIDO" if letter.direction == "emitida" else "RECIBIDO", letter.part, letter.kind,
            letter.number, iso(letter.issued), letter.entity, letter.subject, ", ".join(filter(None, answers)) or None,
            ", ".join(sorted(files[letter.id], key=code_sort_key)) or None, layout.letter_folder(letter),
            letter.legacy_paper_code if letter.legacy_paper_code != letter.paper_code else None])
    order = ["PAQUETES", "DOCUMENTOS", "REQUERIMIENTOS", "RELACIONES", "PROCESAMIENTOS"]
    result = [(name, columns[name], sheets[name]) for name in order]
    result.append(("PUNTOS", POINT_HEADERS, point_rows(ctx, layout)))
    result.append(("CORRESPONDENCIA", ["CODIGO", "TIPO", "PARTE", "CLASE_DOCUMENTO", "NUMERO", "FECHA", "ENTIDAD", "ASUNTO",
                                       "RELACIONADO_CON", "ARCHIVOS", "CARPETA", "CODIGO_ORIGINAL"], correspondence))
    result.append(("LEEME", ["GUIA"], [[line] for line in README.splitlines()]
                   + [[f"Auditoría {layout.audit.code} · {layout.audit.entity} · Etapa: {m.STAGE_LABELS[layout.audit.stage]}"]]))
    return result


POINT_HEADERS = ["ID_PEDIDO", "NUMERO_OFICIO", "FECHA_OFICIO", "REITERATIVOS", "PUNTO", "TEXTO_SOLICITADO",
                 "PEDIDO_TAMBIEN_EN", "PLAZO_QUE_RIGE", "RESPUESTAS", "ARCHIVOS_RELACIONADOS", "ARCHIVOS_SIN_RELACIONAR",
                 "ARCHIVOS_DE_OTROS_PUNTOS", "EVALUACION_VIGENTE", "QUE_FALTA", "CONSULTA_MCP"]
CELL_LIMIT = 32_000  # Excel admite 32 767 caracteres por celda


def cell(values, separator="; "):
    text = separator.join(values)
    if len(text) <= CELL_LIMIT:
        return text or None
    return text[:CELL_LIMIT].rsplit(separator, 1)[0] + f"{separator}… (lista completa con indice_punto)"


def point_rows(ctx, layout):
    """Una fila por numeral de cada pedido: lo pedido y los archivos que debe revisar la IA, por grupo."""
    from . import cadena, evaluacion, mcp_archivos

    rows = []
    with_points = {request.letter_id for request in layout.requests.values()}
    roots = [letter for letter in sorted(layout.letters.values(), key=lambda letter: code_sort_key(letter.paper_code))
             if letter.direction == "emitida" and letter.id in with_points and not cadena.reiterated_letters(ctx, letter.id)]
    for root in roots:
        view = evaluacion.evaluation_view(ctx, root)
        documents = {entry["codigo"]: entry for entry in evaluacion.chain_documents(ctx, cadena.chain_letters(ctx, root))}
        answers = sorted({entry["documento"] for entry in documents.values() if entry["origen"] == "entidad"}, key=code_sort_key)
        for point in view["points"]:
            grouped = mcp_archivos.point_groups(view, point, documents)
            related = []
            for entry, extra in grouped["RELACIONADO_AL_PUNTO"]:
                relation = extra["RELACION_CON_ESTE_PUNTO"][0]
                related.append(f"{entry['codigo']} ({relation['TIPO_RELACION'] or 'SIN TIPO'}, {relation['ESTADO_VALIDACION']})")
            assessment = point["assessment"] or {}
            rows.append([
                root.paper_code, root.number, iso(root.issued),
                ", ".join(entry["paper_code"] for entry in view["letters"] if not entry["root"]) or None,
                point["numeral"], point["text"],
                cell([f"{step['paper_code']} punto {step['numeral']}: {step['text']}"
                      for step in point["requested_in"] if step["item_id"] != point["id"]], "\n"),
                point["due"] if isinstance(point["due"], str) else iso(point["due"]),
                ", ".join(answers) or None, cell(related),
                cell([entry["codigo"] for entry, _ in grouped["SIN_RELACIONAR"]]),
                cell([f"{entry['codigo']} (punto {', '.join(extra['RELACIONADO_CON_PUNTOS'])})"
                      for entry, extra in grouped["RELACIONADO_A_OTRO_PUNTO"]]),
                assessment.get("coverage"), assessment.get("missing") or None,
                f"indice_punto pedido={root.paper_code} punto={point['numeral']}"])
    return rows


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
