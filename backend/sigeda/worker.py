from pathlib import Path
from zipfile import BadZipFile, ZipFile

from celery import Celery
from fastapi import HTTPException

from . import models as m, partes
from .config import CELERY_ALWAYS_EAGER, REDIS_URL, Session
from .extraction import MAX_ARCHIVE_ENTRIES, MAX_ARCHIVE_TOTAL, MAX_CHARS, archive_name, parts, segments
from .security import Scope, set_scope
from .storage import LocalStorage, lock_key, register_document

celery = Celery("sigeda", broker=REDIS_URL)
celery.conf.update(
    task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
    # Un expediente escaneado de cientos de páginas pasa por OCR página a página: puede tardar horas.
    task_soft_time_limit=6 * 3600, task_time_limit=6 * 3600 + 300, task_ignore_result=True,
    broker_transport_options={"visibility_timeout": 7 * 3600}, broker_connection_retry_on_startup=True,
    task_publish_retry=False,
    # Solo para pruebas locales sin Redis: ejecuta la tarea en el mismo proceso.
    task_always_eager=CELERY_ALWAYS_EAGER, task_eager_propagates=False,
)


def set_job(audit_id, job_id, **fields):
    with Session.begin() as db:
        set_scope(db, "audit_id", audit_id)
        row = db.get(m.Job, job_id)
        if row is not None:
            for name, value in fields.items():
                setattr(row, name, value)
            row.updated = m.now()


def index_document(ctx, doc, filename, force=False):
    lock_key(ctx.db, f"extract:{doc.id}")
    ctx.db.refresh(doc)
    if doc.status in ("completo", "parcial") and not force:
        return [] if doc.status == "completo" else ["El documento conserva incidencias de extracción."]
    version = ctx.db.scalar(ctx.query(m.Version).where(m.Version.document_id == doc.id))
    path = LocalStorage().path(version.storage_key)
    # Preserve existing citation IDs when a previous run produced usable text.
    if ctx.db.scalar(ctx.query(m.Chunk).where(m.Chunk.document_id == doc.id).limit(1)):
        return ["La extracción parcial existente se conserva para mantener sus citas."]
    ordinal, total, issues = 0, 0, []
    try:
        for literal, anchor, extractor, method in parts(path, filename):
            if not literal.strip():
                if extractor == "Tesseract":
                    issues.append(f"{anchor}: sin texto OCR disponible.")
                continue
            total += len(literal)
            if total > MAX_CHARS:
                issues.append("Se alcanzó el límite de texto por documento.")
                break
            for fragment in segments(literal):
                ordinal += 1
                ctx.db.add(m.Chunk(audit_id=ctx.audit_id, document_id=doc.id, version_id=version.id,
                                   text=fragment, ordinal=ordinal, anchor=anchor, extractor=extractor,
                                   extractor_version="1", method=method, quality="por_revisar" if method == "ocr" else None))
        if ordinal == 0 and not issues:
            issues.append("No se encontró texto indexable.")
    except ValueError as error:
        issues.append(str(error))
    except Exception as error:
        issues.append(f"El extractor no pudo leer el archivo ({type(error).__name__}).")
    doc.status = "parcial" if issues and ordinal else "error" if issues else "completo"
    return issues


def index_package(ctx, package, original, occurrence, job_id):
    version = ctx.db.scalar(ctx.query(m.Version).where(m.Version.document_id == original.id))
    errors = []
    processed = 0
    with ZipFile(LocalStorage().path(version.storage_key)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_TOTAL:
            return ["El paquete supera el límite de cantidad o tamaño descomprimido."], 0
        seen = set()
        files = [entry for entry in entries if not entry.is_dir()]
        for entry in files:
            try:
                name = archive_name(entry)
                if name in seen:
                    raise ValueError("Ruta duplicada dentro del paquete.")
                seen.add(name)
                if Path(name).suffix.lower() in {".zip", ".rar", ".7z"}:
                    raise ValueError("El MVP conserva el paquete original y no abre comprimidos anidados.")
                with ctx.db.begin_nested(), archive.open(entry) as stream:
                    existing = ctx.db.scalar(ctx.query(m.Occurrence).where(
                        m.Occurrence.package_id == package.id, m.Occurrence.path == name,
                    ))
                    if existing:
                        document = ctx.get(m.Document, existing.document_id)
                    else:
                        document = register_document(ctx, stream, Path(name).name[:250], original.group)
                        ctx.add(m.Occurrence, document_id=document.id, package_id=package.id,
                                path=name, letter_id=occurrence.letter_id, receipt_id=occurrence.receipt_id)
                    errors.extend(f"{name}: {issue}" for issue in index_document(ctx, document, name, force=True))
                processed += 1
                set_job(ctx.audit_id, job_id, progress=min(95, round(processed * 100 / len(files))))
            except (ValueError, RuntimeError, OSError, BadZipFile, HTTPException) as error:
                errors.append(f"{entry.filename[:180]}: {str(error) if isinstance(error, ValueError) else 'No se pudo leer el elemento.'}")
    return errors or (["El paquete no contiene archivos."] if not processed else []), processed


@celery.task(name="sigeda.process_document")
def process_document(audit_id, job_id):
    with Session.begin() as db:
        set_scope(db, "audit_id", audit_id)
        ctx = Scope(db, audit_id, "", "worker")
        lock_key(db, f"job:{job_id}")
        job = db.get(m.Job, job_id)
        if job is None or job.status not in ("pendiente", "procesando"):
            return
        set_job(audit_id, job_id, status="procesando", progress=0, attempts=job.attempts + 1)
        document = ctx.get(m.Document, job.document_id)
        occurrence = ctx.get(m.Occurrence, job.occurrence_id)
        large = partes.needs_parts(document) and partes.latest_version(ctx, document.id)
        large = partes.Stored(large.storage_key) if large else None  # se usa después de cerrar la sesión
        try:
            if job.package_id:
                issues, count = index_package(ctx, ctx.get(m.Package, job.package_id), document, occurrence, job_id)
                document.status = "parcial" if issues and count else "error" if issues else "completo"
            else:
                issues = index_document(ctx, document, occurrence.path, force=True)
            completed = document.status
            job.status, job.errors, job.progress = completed, issues[:100], 100
            job.updated = m.now()
        except Exception as error:
            db.rollback()
            set_job(audit_id, job_id, status="error", errors=[f"Fallo de procesamiento ({type(error).__name__})."])
    if large:  # PDF de más de 200 MB: partes para lectura, después de guardar el índice (fuera de la transacción)
        partes.ensure(large, wait=True)
