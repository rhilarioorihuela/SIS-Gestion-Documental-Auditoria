from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import Annotated

from fastapi import File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from openpyxl import Workbook
from sqlalchemy import String, cast, exists, func, literal_column, or_, select

from . import models as m, schemas as s
from .providers import OpenAIProvider
from .storage import LocalStorage, register_document
from .worker import process_document
from .workflow import Access, audits, correspondence, listing, log, matrix, row, settings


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
def documents(ctx: Access):
    records = listing(ctx, m.Document, order=m.Document.created.desc())
    occurrences = listing(ctx, m.Occurrence)
    for record in records:
        record["occurrences"] = [entry for entry in occurrences if entry["document_id"] == record["id"]]
    return records


@audits.post("/documents", status_code=201)
def upload(ctx: Access, file: Annotated[UploadFile, File()],
           group: Annotated[str, Form()] = "00_ENTRADA", letter_id: Annotated[str | None, Form()] = None,
           receipt_id: Annotated[str | None, Form()] = None):
    if group not in settings(ctx).groups:
        raise HTTPException(422, "Seleccione un grupo documental válido.")
    if letter_id:
        ctx.get(m.Correspondence, letter_id)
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


@audits.get("/documents/{document_id}/source")
def source(document_id: str, ctx: Access, version_id: str | None = None):
    document = ctx.get(m.Document, document_id)
    versions = ctx.query(m.Version).where(m.Version.document_id == document_id).order_by(m.Version.number.desc())
    if version_id:
        versions = versions.where(m.Version.id == version_id)
    version = ctx.db.scalar(versions.limit(1))
    if version is None or version.provider != "local":
        raise HTTPException(404, "La versión de la fuente no está disponible.")
    path = LocalStorage().path(version.storage_key)
    if not path.is_file():
        raise HTTPException(404, "El archivo original no está disponible.")
    return FileResponse(path, media_type="application/octet-stream", filename=document.name,
                        headers={"Cache-Control": "no-store"})


@audits.get("/jobs")
def jobs(ctx: Access):
    return [{**row(job), "document_name": ctx.get(m.Document, job.document_id).name}
            for job in ctx.db.scalars(ctx.query(m.Job).order_by(m.Job.updated.desc()))]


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
                    m.Document.sha256 == data.query, attached)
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


def spreadsheet(filename, headers, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = filename[:31]
    sheet.append(headers)
    for values in rows:
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@")):
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        length = max(len(str(cell.value or "")) for cell in column)
        sheet.column_dimensions[column[0].column_letter].width = min(65, max(14, length + 3))
    output = BytesIO()
    book.save(output)
    return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'})


@audits.get("/exports/{kind}")
def export(kind: str, ctx: Access):
    if kind == "matriz":
        from collections import defaultdict

        references = defaultdict(list)
        for evidence in listing(ctx, m.Evidence, m.Evidence.state == "confirmada"):
            document = ctx.get(m.Document, evidence["document_id"])
            chunk = ctx.get(m.Chunk, evidence["chunk_id"]) if evidence["chunk_id"] else None
            references[evidence["item_id"]].append(
                f"{document.code or document.id} · {document.name}"
                + (f" · {chunk.anchor} · fragmento {chunk.id}" if chunk else "")
            )
        return spreadsheet(kind, ["Oficio", "Numeral", "Texto solicitado", "Vencimiento", "Cobertura", "Documentos confirmados",
                                  "Faltantes", "Vigencia de evaluación", "Referencias confirmadas"],
                           [[item["letter_number"], item["numeral"], item["text"], item["due"],
                             (item["assessment"] or {}).get("coverage", "pendiente"), item["evidence_count"],
                             (item["assessment"] or {}).get("missing"),
                             "Desactualizada" if item["assessment"] and item["assessment"]["stale"] else None,
                             "\n".join(references[item["id"]])[:32767]]
                            for item in matrix(ctx)])
    if kind == "inventario":
        return spreadsheet(kind, ["ID", "Código", "Nombre", "Grupo", "SHA-256", "Tamaño", "Estado", "Ocurrencias"],
                           [[d["id"], d["code"], d["name"], d["group"], d["sha256"], d["size"], d["status"], len(d["occurrences"])]
                            for d in documents(ctx)])
    if kind == "correspondencia":
        return spreadsheet(kind, ["Dirección", "Tipo", "Número", "Emisión", "Código", "Entidad", "Asunto",
                                  "Recepción efectiva", "Canal", "SGD"],
                           [[c["direction"], c["kind"], c["number"], c["issued"], c["paper_code"], c["entity"],
                             c["subject"], event.get("received"), event.get("channel"), ", ".join(event.get("sgd_codes", []))]
                            for c in correspondence(ctx) for event in c["receipts"] or [{}]])
    raise HTTPException(404, "La exportación solicitada no existe.")
