from contextlib import contextmanager
import hashlib
from pathlib import Path
import os
import tempfile

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from . import models as m
from .config import MAX_UPLOAD, MAX_UPLOAD_MB, STORAGE


class LocalStorage:
    def __init__(self, root=STORAGE):
        self.root = root

    def path(self, key):
        candidate = (self.root / key).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("La ubicación queda fuera del almacenamiento.")
        return candidate

    @contextmanager
    def store(self, audit_id, stream, limit=MAX_UPLOAD):
        folder = self.path(audit_id)
        folder.mkdir(parents=True, exist_ok=True)
        digest, size = hashlib.sha256(), 0
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as target:
                temporary = Path(target.name)
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    size += len(block)
                    if size > limit:
                        raise HTTPException(413, f"El archivo supera el límite de {MAX_UPLOAD_MB} MB por archivo.")
                    digest.update(block)
                    target.write(block)
            if size == 0:
                raise HTTPException(422, "El archivo está vacío.")
            sha = digest.hexdigest()
            key = f"{audit_id}/{sha}"
            try:
                os.link(temporary, self.path(key))
            except FileExistsError:
                pass
            yield key, sha, size
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def register_document(ctx, stream, name, group):
    import mimetypes

    with LocalStorage().store(ctx.audit_id, stream) as (key, sha, size):
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        document_id = ctx.db.scalar(
            insert(m.Document).values(audit_id=ctx.audit_id, name=name, sha256=sha, size=size,
                                      mime=mime, group=group)
            .on_conflict_do_nothing(index_elements=["audit_id", "sha256"]).returning(m.Document.id)
        )
        if document_id is None:
            existing = ctx.db.scalar(ctx.query(m.Document).where(m.Document.sha256 == sha).with_for_update())
            has_version = ctx.db.scalar(ctx.query(m.Version).where(m.Version.document_id == existing.id)
                                        .with_only_columns(m.Version.id).limit(1))
            if not has_version:
                # Registro histórico del índice cuyo original llega ahora: se concilia por SHA-256 real.
                ctx.add(m.Version, document_id=existing.id, sha256=sha, storage_key=key)
                if existing.status == "historico":
                    existing.status = "pendiente"
                if not existing.size:
                    existing.size = size
            return existing
        ctx.add(m.Version, document_id=document_id, sha256=sha, storage_key=key)
        return ctx.get(m.Document, document_id)


def lock_key(db, value):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": value})
