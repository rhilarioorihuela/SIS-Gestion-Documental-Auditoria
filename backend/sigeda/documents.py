from collections import defaultdict
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import Annotated

from fastapi import File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import String, cast, exists, func, literal_column, or_, select

from . import expediente, models as m, papers, schemas as s, vigencia
from .providers import OpenAIProvider
from .storage import LocalStorage, register_document
from .worker import process_document
from .workflow import Access, audits, correspondence, grouped, listing, log, matrix, row, settings


def enqueue(ctx, job):
    from kombu.exceptions import OperationalError

    result = row(job)
    ctx.db.commit()
    try:
        process_document.delay(ctx.audit_id, job.id)
    except (OperationalError, OSError):
        # The durable pending record remains available to dispatch again.
        result["queue_error"] = "La cola no está disponible. Reintente desde Procesamientos."
    return result


@audits.get("/documents")
def documents(ctx: Access, group: str | None = None, status: str | None = None, q: str | None = None,
              limit: int = 2000, offset: int = 0):
    query = ctx.query(m.Document).where(vigencia.visible_document())  # sin los archivos de comunicaciones anuladas
    if group:
        query = query.where(m.Document.group == group)
    if status:
        query = query.where(m.Document.status == status)
    if q:
        pattern = "%" + q[:120].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(or_(m.Document.name.ilike(pattern, escape="\\"), m.Document.code.ilike(pattern, escape="\\"),
                                m.Document.description.ilike(pattern, escape="\\")))
    query = query.order_by(m.Document.created.desc(), m.Document.code).offset(max(0, offset)).limit(max(1, min(limit, 5000)))
    records = [row(record) for record in ctx.db.scalars(query)]
    occurrences = grouped(listing(ctx, m.Occurrence, m.Occurrence.document_id.in_([r["id"] for r in records])), "document_id")
    for record in records:
        record["occurrences"] = occurrences.get(record["id"], [])
    return records


@audits.post("/documents", status_code=201)
def upload(ctx: Access, file: Annotated[UploadFile, File()],
           group: Annotated[str, Form()] = "00_ENTRADA", letter_id: Annotated[str | None, Form()] = None,
           receipt_id: Annotated[str | None, Form()] = None, main: Annotated[bool, Form()] = False):
    if group not in settings(ctx).groups:
        raise HTTPException(422, "Seleccione un grupo documental válido.")
    if letter_id and ctx.get(m.Correspondence, letter_id).annulled:
        raise HTTPException(422, "La comunicación está anulada: no admite archivos.")
    if receipt_id:
        receipt = ctx.get(m.Receipt, receipt_id)
        if letter_id and receipt.letter_id != letter_id:
            raise HTTPException(422, "La recepción no pertenece a la comunicación seleccionada.")
        letter_id = receipt.letter_id
    name = Path((file.filename or "documento").replace("\\", "/")).name[:250]
    if not name or any(ord(char) < 32 for char in name):
        raise HTTPException(422, "El nombre del archivo es inválido.")
    document = register_document(ctx, file.file, name, group)
    package = ctx.add(m.Package, document_id=document.id) if Path(name).suffix.lower() == ".zip" else None
    occurrence = ctx.add(m.Occurrence, document_id=document.id, letter_id=letter_id, receipt_id=receipt_id, path=name)
    papers.assign_attachment(ctx, occurrence, main=bool(letter_id) and main)
    job = ctx.add(m.Job, document_id=document.id, occurrence_id=occurrence.id, package_id=package.id if package else None)
    log(ctx, "documento_registrado", document.id)
    return {"document": row(document), "job": enqueue(ctx, job)}


@audits.get("/documents/{document_id}")
def document_details(document_id: str, ctx: Access):
    document = ctx.get(m.Document, document_id)
    return {**row(document),
            "versions": listing(ctx, m.Version, m.Version.document_id == document_id, order=m.Version.number),
            "fragments": listing(ctx, m.Chunk, m.Chunk.document_id == document_id, order=m.Chunk.ordinal),
            "occurrences": listing(ctx, m.Occurrence, m.Occurrence.document_id == document_id)}


# Formatos que el navegador muestra sin ejecutar código. HTML, SVG y otros se descargan, nunca se abren en el sistema.
PREVIEWABLE = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp", ".txt": "text/plain; charset=utf-8"}


@audits.get("/documents/{document_id}/source")
def source(document_id: str, ctx: Access, version_id: str | None = None, inline: bool = False):
    """Archivo original. Con inline=true se entrega para verlo en el visor (solo formatos seguros)."""
    document = ctx.get(m.Document, document_id)
    versions = ctx.query(m.Version).where(m.Version.document_id == document_id).order_by(m.Version.number.desc())
    if version_id:
        versions = versions.where(m.Version.id == version_id)
    version = ctx.db.scalar(versions.limit(1))
    if version is None and document.origin == "historico":
        raise HTTPException(404, "Registro histórico del índice: el original aún no se ha cargado ni conciliado.")
    if version is None or version.provider != "local":
        raise HTTPException(404, "La versión de la fuente no está disponible.")
    path = LocalStorage().path(version.storage_key)
    if not path.is_file():
        raise HTTPException(404, "El archivo original no está disponible.")
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if inline:
        media_type = PREVIEWABLE.get(Path(document.name).suffix.lower())
        if media_type is None:
            raise HTTPException(415, "Este tipo de archivo no se puede ver en el sistema. Descárguelo para abrirlo.")
        return FileResponse(path, media_type=media_type, filename=document.name, content_disposition_type="inline",
                            headers=headers)
    return FileResponse(path, media_type="application/octet-stream", filename=document.name, headers=headers)


@audits.get("/jobs")
def jobs(ctx: Access, limit: int = 500):
    query = (select(m.Job, m.Document.name)
             .join(m.Document, (m.Document.id == m.Job.document_id) & (m.Document.audit_id == m.Job.audit_id))
             .where(m.Job.audit_id == ctx.audit_id).order_by(m.Job.updated.desc()).limit(max(1, min(limit, 5000))))
    return [{**row(job), "document_name": name} for job, name in ctx.db.execute(query)]


@audits.post("/jobs/{job_id}/retry")
def retry(job_id: str, ctx: Access):
    job = ctx.db.scalar(ctx.query(m.Job).where(m.Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(404, "Procesamiento no disponible.")
    if job.status == "completo" or (job.status == "procesando" and job.updated > m.now() - timedelta(minutes=10)):
        raise HTTPException(409, "El procesamiento está activo o ya se completó.")
    job.status = "pendiente"
    job.updated = m.now()
    return enqueue(ctx, job)


def fragment_view(ctx, chunk):
    document = ctx.get(m.Document, chunk.document_id)
    return {
        "document": row(document), "fragment": row(chunk),
        "occurrences": listing(ctx, m.Occurrence, m.Occurrence.document_id == document.id),
    }


@audits.post("/search")
def search(data: s.SearchInput, ctx: Access):
    language = literal_column("'spanish'::regconfig")
    query = func.websearch_to_tsquery(language, data.query)
    tsv = func.to_tsvector(language, m.Chunk.text)
    escaped = data.query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    group = [m.Document.group == data.group] if data.group else []
    group.append(vigencia.visible_document())  # el buscador no encuentra lo anulado
    common = ctx.query(m.Chunk).join(m.Document, (m.Document.id == m.Chunk.document_id)
                                     & (m.Document.audit_id == m.Chunk.audit_id)).where(*group)
    matches = list(ctx.db.scalars(common.where(
        or_(tsv.op("@@")(query), m.Chunk.text.ilike(pattern, escape="\\"))
    ).order_by(func.ts_rank_cd(tsv, query).desc(), m.Chunk.id).limit(40)))
    mode = "textual"
    if data.mode == "hibrida":
        provider = OpenAIProvider(settings(ctx))
        vectors = ctx.query(m.Embedding).where(
            m.Embedding.model == provider.embedding_model, m.Embedding.model_version == "1",
            m.Embedding.dimension == 1536,
        )
        if ctx.db.scalar(vectors.with_only_columns(m.Embedding.id).limit(1)):
            embedding = provider.embeddings([data.query])[0]
            semantic = list(ctx.db.scalars(common.join(m.Embedding, (m.Embedding.chunk_id == m.Chunk.id)
                                                       & (m.Embedding.audit_id == m.Chunk.audit_id)).where(
                m.Embedding.model == provider.embedding_model, m.Embedding.model_version == "1",
                m.Embedding.dimension == 1536,
            ).order_by(m.Embedding.vector.cosine_distance(embedding)).limit(40)))
            result = {}
            scores = {}
            for queue in (matches, semantic):
                for rank, fragment in enumerate(queue, 1):
                    result[fragment.id] = fragment
                    scores[fragment.id] = scores.get(fragment.id, 0) + 1 / (60 + rank)
            matches = [result[key] for key in sorted(scores, key=scores.get, reverse=True)]
            mode = "hibrida"
    attached = exists(
        select(m.Occurrence.id).join(m.Correspondence, (m.Correspondence.id == m.Occurrence.letter_id)
                                    & (m.Correspondence.audit_id == m.Occurrence.audit_id))
        .outerjoin(m.Receipt, (m.Receipt.id == m.Occurrence.receipt_id) & (m.Receipt.audit_id == m.Occurrence.audit_id))
        .where(m.Occurrence.document_id == m.Document.id, m.Occurrence.audit_id == ctx.audit_id,
               or_(m.Correspondence.number.ilike(pattern, escape="\\"), m.Correspondence.paper_code.ilike(pattern, escape="\\"),
                   cast(m.Receipt.sgd_codes, String).ilike(pattern, escape="\\")))
    )
    metadata = list(ctx.db.scalars(ctx.query(m.Document).where(
        *group, or_(m.Document.name.ilike(pattern, escape="\\"), m.Document.code.ilike(pattern, escape="\\"),
                    m.Document.doc_number.ilike(pattern, escape="\\"), m.Document.description.ilike(pattern, escape="\\"),
                    m.Document.sha256 == data.query.lower(), attached)
    ).order_by(m.Document.name).limit(30)))
    results = [fragment_view(ctx, chunk) for chunk in matches[:25]]
    seen = {result["document"]["id"] for result in results}
    results.extend({"document": row(document), "fragment": None,
                    "occurrences": listing(ctx, m.Occurrence, m.Occurrence.document_id == document.id)}
                   for document in metadata if document.id not in seen)
    return {"mode": mode, "results": results,
            "limitation": "No existen vectores compatibles. Se muestran coincidencias textuales." if data.mode != mode else None}


@audits.post("/documents/{document_id}/embeddings")
def embed(document_id: str, ctx: Access):
    ctx.get(m.Document, document_id)
    provider = OpenAIProvider(settings(ctx))
    already = ctx.query(m.Embedding).where(
        m.Embedding.model == provider.embedding_model, m.Embedding.model_version == "1",
    ).with_only_columns(m.Embedding.chunk_id)
    fragments = list(ctx.db.scalars(ctx.query(m.Chunk).where(
        m.Chunk.document_id == document_id, ~m.Chunk.id.in_(already),
    ).order_by(m.Chunk.ordinal).limit(12)))
    if fragments:
        vectors = provider.embeddings([chunk.text for chunk in fragments])
        for chunk, vector in zip(fragments, vectors, strict=True):
            ctx.add(m.Embedding, chunk_id=chunk.id, model=provider.embedding_model, vector=vector)
    log(ctx, "embeddings_registrados", document_id)
    return {"created": len(fragments), "model": provider.embedding_model}


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def fill_sheet(sheet, headers, rows):
    sheet.append(headers)
    for title in sheet[1]:
        title.font, title.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0047B3")
        title.alignment = Alignment(vertical="center")
    widths = [len(str(header)) for header in headers]
    for values in rows:
        sheet.append([value[:32767] if isinstance(value, str) else value for value in values])
        for index, cell in enumerate(sheet[sheet.max_row]):
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if isinstance(cell.value, str):
                # Evita inyección de fórmulas al abrir la exportación en Excel.
                if cell.value.startswith(("=", "+", "-", "@", "\t", "\r")):
                    cell.data_type = "s"
                if index < len(widths):
                    widths[index] = max(widths[index], min(len(cell.value), 130))
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = min(65 if len(headers) > 1 else 130, max(12, width + 5))


def workbook(filename, sheets):
    book = Workbook()
    book.remove(book.active)
    for title, headers, rows in sheets:
        fill_sheet(book.create_sheet(title[:31]), headers, rows)
    output = BytesIO()
    book.save(output)
    return Response(output.getvalue(), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'})


def spreadsheet(filename, headers, rows):
    return workbook(filename, [(filename, headers, rows)])


@audits.get("/exports/{kind}")
def export(kind: str, ctx: Access):
    log(ctx, "exportacion_generada", ctx.audit_id, kind=kind)
    if kind == "matriz":
        references = defaultdict(list)
        documents_ = {document.id: document for document in ctx.db.scalars(ctx.query(m.Document))}
        chunks = {chunk.id: chunk for chunk in ctx.db.scalars(ctx.query(m.Chunk).where(m.Chunk.id.in_(
            ctx.query(m.Evidence).where(m.Evidence.state == "confirmada").with_only_columns(m.Evidence.chunk_id))))}
        for evidence in ctx.db.scalars(ctx.query(m.Evidence).where(m.Evidence.state.in_(("confirmada", "importada")))):
            document = documents_[evidence.document_id]
            chunk = chunks.get(evidence.chunk_id)
            references[(evidence.item_id, evidence.state)].append(
                f"{document.code or document.id} · {document.name}" + (f" · {chunk.anchor} · fragmento {chunk.id}" if chunk else ""))
        return spreadsheet(kind, ["Requerimiento", "Oficio", "Numeral", "Texto solicitado", "Vencimiento", "Estado histórico",
                                  "Cobertura SADE", "Documentos confirmados", "Relaciones importadas", "Faltantes",
                                  "Vigencia de evaluación", "Referencias confirmadas", "Referencias importadas (sin verificar)"],
                           [[item["request_code"], item["letter_number"], item["numeral"], item["text"], item["due"],
                             item["legacy_status"], (item["assessment"] or {}).get("coverage", "pendiente"), item["evidence_count"],
                             item["imported_count"], (item["assessment"] or {}).get("missing"),
                             "Desactualizada" if item["assessment"] and item["assessment"]["stale"] else None,
                             "\n".join(references[(item["id"], "confirmada")]), "\n".join(references[(item["id"], "importada")])]
                            for item in matrix(ctx)])
    if kind == "inventario":
        return spreadsheet(kind, ["ID", "Código", "Nombre", "Grupo", "Tipo", "Origen", "SHA-256", "Tamaño", "Estado",
                                  "Ocurrencias", "Rutas"],
                           [[d["id"], d["code"], d["name"], d["group"], d["kind"], d["origin"], d["sha256"], d["size"], d["status"],
                             len(d["occurrences"]), "\n".join(o["path"] for o in d["occurrences"])]
                            for d in documents(ctx, limit=5000)])
    if kind == "correspondencia":
        letters = correspondence(ctx, order="codigo")
        titles = {letter["id"]: letter["paper_code"] or letter["number"] or letter["subject"][:40] for letter in letters}
        return spreadsheet(kind, ["Código", "Dirección", "Parte", "Tipo", "Número", "Emisión", "Entidad", "Asunto", "Comentario",
                                  "Recepción efectiva", "Canal", "SGD", "Vinculado a", "Archivos", "Código original"],
                           [[c["paper_code"], c["direction"], c["part"], c["kind"], c["number"], c["issued"], c["entity"], c["subject"],
                             c["comment"], event.get("received"), event.get("channel"), ", ".join(event.get("sgd_codes", [])),
                             ", ".join(f"{link['kind']}: {titles.get(link['target_id'], '')}" for link in c["links"]),
                             "\n".join(f"{f['paper_code']} · {f['name']}" for f in c["files"]),
                             c["legacy_paper_code"] if c["legacy_paper_code"] != c["paper_code"] else None]
                            for c in letters for event in c["receipts"] or [{}]])
    if kind == "indice":
        return workbook("indice_documental", expediente.index_sheets(ctx))
    if kind == "expediente":
        return expediente.package(ctx)
    raise HTTPException(404, "La exportación solicitada no existe.")

