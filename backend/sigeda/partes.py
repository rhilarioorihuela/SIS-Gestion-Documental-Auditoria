"""Partes para lectura de PDF grandes.

El original se conserva intacto (con su huella y su código C) como evidencia. Si un PDF pesa más de READ_PART_MB
(200 MB por defecto), el sistema genera copias por rango de páginas de menor tamaño para que una IA u otra herramienta
pueda leerlas: se descargan desde «Anexos y puntos» y van en el expediente ZIP en lugar del original grande.

Las partes se guardan junto al original («<huella>.partes/») con un manifiesto JSON; no llevan código propio ni
relaciones: todo se registra sobre el original.
"""

import json
import os
from pathlib import Path, PurePosixPath
import re
import threading

from fastapi import HTTPException
from fastapi.responses import FileResponse

from . import models as m
from .storage import LocalStorage
from .workflow import Access, audits

MB = 1024 * 1024
PART_LIMIT = int(os.environ.get("READ_PART_MB", "200")) * MB
TARGET = int(PART_LIMIT * 0.85)  # margen: el tamaño final de cada parte se conoce solo al guardarla
MANIFEST = "manifiesto.json"
GENERATING: set[str] = set()
GUARD = threading.Lock()


class Stored:
    """Referencia mínima a una versión guardada (sirve fuera de la sesión de base de datos)."""
    def __init__(self, storage_key):
        self.storage_key = storage_key


def needs_parts(document):
    return bool(document and document.name.lower().endswith(".pdf") and (document.size or 0) > PART_LIMIT)


def latest_version(ctx, document_id):
    version = ctx.db.scalar(ctx.query(m.Version).where(m.Version.document_id == document_id)
                            .order_by(m.Version.number.desc()).limit(1))
    return version if version is not None and version.provider == "local" else None


def folder_for(version):
    return LocalStorage().path(f"{version.storage_key}.partes")


def manifest(version):
    path = folder_for(version) / MANIFEST
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def split(source: Path, folder: Path):
    """Divide el PDF por rangos de páginas en partes de hasta PART_LIMIT. Devuelve el manifiesto."""
    import pymupdf

    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("parte-*.pdf*"):
        old.unlink(missing_ok=True)
    size = source.stat().st_size
    parts, oversized = [], []
    with pymupdf.open(source, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("El PDF está cifrado: no se puede dividir.")
        total = len(pdf)
        per_page = max(1, size / max(total, 1))
        start = 0
        while start < total:
            count = max(1, min(total - start, int(TARGET / per_page)))
            while True:
                target = folder / f"parte-{len(parts) + 1}.pdf.tmp"
                piece = pymupdf.open()
                try:
                    piece.insert_pdf(pdf, from_page=start, to_page=start + count - 1)
                    piece.save(target, garbage=3, deflate=True)
                finally:
                    piece.close()
                weight = target.stat().st_size
                if weight <= PART_LIMIT or count == 1:
                    break
                count = max(1, int(count * TARGET / weight))  # salió más pesada: menos páginas
            final = folder / f"parte-{len(parts) + 1}.pdf"
            os.replace(target, final)
            entry = {"n": len(parts) + 1, "first": start + 1, "last": start + count, "size": weight, "file": final.name}
            if weight > PART_LIMIT:
                oversized.append(entry["n"])  # una sola página que por sí misma supera el límite
            parts.append(entry)
            start += count
    data = {"pages": total, "source_size": size, "limit": PART_LIMIT, "parts": parts, "oversized": oversized}
    temporary = folder / f"{MANIFEST}.tmp"
    temporary.write_text(json.dumps(data), encoding="utf-8")
    os.replace(temporary, folder / MANIFEST)
    return data


def ensure(version, wait=False):
    """Genera las partes si faltan. Con wait=False lo hace en segundo plano y devuelve None mientras tanto."""
    ready = manifest(version)
    if ready is not None:
        return ready
    key = version.storage_key
    with GUARD:
        if key in GENERATING:
            busy = True
        else:
            GENERATING.add(key)
            busy = False
    if busy and not wait:
        return None
    source, folder = LocalStorage().path(key), folder_for(version)

    def run():
        try:
            if source.is_file():
                split(source, folder)
        except Exception as error:  # se informa en el manifiesto de error; el original sigue disponible
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "error.txt").write_text(f"{type(error).__name__}: {error}"[:500], encoding="utf-8")
        finally:
            with GUARD:
                GENERATING.discard(key)

    if busy:  # otro proceso la está generando y se pidió esperar: se espera a que termine
        import time
        while manifest(version) is None and key in GENERATING:
            time.sleep(2)
        return manifest(version)
    (folder / "error.txt").unlink(missing_ok=True)
    if wait:
        run()
        return manifest(version)
    threading.Thread(target=run, daemon=True, name=f"partes-{key[-12:]}").start()
    return None


def summary(ctx, document):
    """Estado de las partes para la vista de anexos (None si el archivo no las necesita)."""
    if not needs_parts(document):
        return None
    version = latest_version(ctx, document.id)
    if version is None:
        return None
    ready = manifest(version)
    if ready is not None:
        return {"state": "listo", "pages": ready["pages"], "parts": ready["parts"]}
    error = folder_for(version) / "error.txt"
    if error.is_file() and version.storage_key not in GENERATING:
        return {"state": "error", "detail": error.read_text(encoding="utf-8")}
    return {"state": "generando" if version.storage_key in GENERATING else "pendiente"}


def part_name(base, part, count):
    stem = PurePosixPath(base).stem
    return f"{stem}_parte-{part['n']}-de-{count}_pags-{part['first']}-{part['last']}.pdf"


def paper_code(ctx, document_id):
    occurrence = ctx.db.scalar(ctx.query(m.Occurrence).where(
        m.Occurrence.document_id == document_id, ~m.Occurrence.annulled, m.Occurrence.paper_code.is_not(None)).limit(1))
    return occurrence.paper_code if occurrence else None


@audits.get("/documents/{document_id}/reading-parts")
def reading_parts(document_id: str, ctx: Access):
    """Partes para lectura de un PDF grande; si aún no existen, empieza a generarlas en segundo plano."""
    document = ctx.get(m.Document, document_id)
    if not needs_parts(document):
        return {"state": "no_requiere", "limit_mb": PART_LIMIT // MB}
    version = latest_version(ctx, document_id)
    if version is None:
        raise HTTPException(404, "El archivo original no está disponible.")
    error = folder_for(version) / "error.txt"
    if not error.is_file():
        ensure(version)
    return {**summary(ctx, document), "limit_mb": PART_LIMIT // MB}


@audits.post("/documents/{document_id}/reading-parts/retry")
def retry_parts(document_id: str, ctx: Access):
    document = ctx.get(m.Document, document_id)
    version = latest_version(ctx, document_id)
    if not needs_parts(document) or version is None:
        raise HTTPException(422, "Este archivo no necesita partes para lectura.")
    (folder_for(version) / "error.txt").unlink(missing_ok=True)
    ensure(version)
    return summary(ctx, document)


@audits.get("/documents/{document_id}/reading-parts/{number}")
def reading_part(document_id: str, number: int, ctx: Access):
    document = ctx.get(m.Document, document_id)
    version = latest_version(ctx, document_id)
    ready = manifest(version) if version is not None and needs_parts(document) else None
    if ready is None:
        raise HTTPException(404, "Las partes para lectura aún no están listas.")
    part = next((entry for entry in ready["parts"] if entry["n"] == number), None)
    if part is None:
        raise HTTPException(404, "No existe esa parte.")
    code = paper_code(ctx, document_id)
    base = f"{code} - {document.name}" if code else document.name
    filename = re.sub(r'[\\/:*?"<>|]+', "_", part_name(base, part, len(ready["parts"])))
    return FileResponse(folder_for(version) / part["file"], media_type="application/octet-stream", filename=filename,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
