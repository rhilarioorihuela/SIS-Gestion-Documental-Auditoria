from datetime import timedelta
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session as Database

from .config import DEMO_MODE, JWT_SECRET, Session
from .models import Member, now

bearer = HTTPBearer(auto_error=False)


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f"{salt}:{digest.hex()}"


def verify_password(password, stored):
    return hmac.compare_digest(password_hash(password, stored.split(":", 1)[0]), stored)


def token(user_id):
    return jwt.encode({"sub": user_id, "exp": now() + timedelta(hours=8)}, JWT_SECRET, algorithm="HS256")


def session():
    with Session.begin() as db:
        yield db


def set_scope(db, name, value):
    db.execute(text("SELECT set_config(:name, :value, true)"), {"name": f"sigeda.{name}", "value": value})


def current_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if not DEMO_MODE:
        raise HTTPException(503, "La autenticación institucional está pendiente de implementación.")
    try:
        return jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"])["sub"]
    except (AttributeError, KeyError, jwt.InvalidTokenError):
        raise HTTPException(401, "Inicie sesión para continuar.") from None


@dataclass
class Scope:
    db: Database
    audit_id: str
    user_id: str
    role: str

    def query(self, table):
        return select(table).where(table.audit_id == self.audit_id)

    def get(self, table, value):
        row = self.db.scalar(self.query(table).where(table.id == value))
        if row is None:
            raise HTTPException(404, "El registro no está disponible en esta auditoría.")
        return row

    def add(self, table, **fields):
        row = table(audit_id=self.audit_id, **fields)
        self.db.add(row)
        self.db.flush()
        return row


def authorized(audit_id: UUID, user_id: Annotated[str, Depends(current_user)],
               db: Annotated[Database, Depends(session)]):
    audit_id = str(audit_id)
    set_scope(db, "user_id", user_id)
    role = db.scalar(select(Member.role).where(Member.audit_id == audit_id, Member.user_id == user_id))
    if role is None:
        raise HTTPException(404, "Auditoría no disponible.")
    set_scope(db, "audit_id", audit_id)
    return Scope(db, audit_id, user_id, role)
