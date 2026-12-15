from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import hmac
import re
import secrets
import string
import threading
import time
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session as Database

from .config import AUTH_MODE, JWT_SECRET, SESSION_HOURS, Session
from .models import Audit, Member, SecurityEvent, User, now

bearer = HTTPBearer(auto_error=False)
ISSUER = "sigeda"
AUDIENCE = "sigeda-web"

# --- Contraseñas -----------------------------------------------------------------------------
# Formato actual: scrypt$N$r$p$sal$hash. Se aceptan hashes heredados "sal:hash" (N=16384) y se
# actualizan al iniciar sesión.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
COMMON = {"contraseña", "contrasena", "password", "123456789012", "sigeda", "contraloria", "auditoria", "qwerty"}


def _scrypt(password, salt, n, r, p):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=n, r=r, p=p, maxmem=128 * 1024 * 1024).hex()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt}${_scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)}"


def verify_password(password, stored):
    try:
        if stored.startswith("scrypt$"):
            _, n, r, p, salt, digest = stored.split("$")
            return hmac.compare_digest(_scrypt(password, salt, int(n), int(r), int(p)), digest)
        salt, digest = stored.split(":", 1)
        return hmac.compare_digest(_scrypt(password, salt, 16384, 8, 1), digest)
    except (ValueError, TypeError):
        return False


def needs_rehash(stored):
    return not stored.startswith(f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}$")


def password_problems(password, email="", name=""):
    problems = []
    if len(password) < 12:
        problems.append("al menos 12 caracteres")
    if len(password) > 128:
        problems.append("como máximo 128 caracteres")
    classes = sum(bool(re.search(pattern, password)) for pattern in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    if classes < 3:
        problems.append("al menos tres tipos de caracteres (minúsculas, mayúsculas, números, símbolos)")
    lowered = password.lower()
    local = email.split("@", 1)[0].lower()
    if (local and len(local) >= 4 and local in lowered) or any(
        len(part) >= 4 and part.lower() in lowered for part in name.split()
    ):
        problems.append("no incluir el correo ni el nombre")
    if lowered in COMMON or len(set(password)) < 5:
        problems.append("no ser una contraseña común o repetitiva")
    return problems


def check_password_policy(password, email="", name=""):
    problems = password_problems(password, email, name)
    if problems:
        raise HTTPException(422, "La contraseña debe tener " + "; ".join(problems) + ".")


def temporary_password():
    alphabet = string.ascii_letters + string.digits
    while True:
        candidate = "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(4))
        if not password_problems(candidate):
            return candidate


# --- Sesiones -------------------------------------------------------------------------------
def token(user):
    issued = now()
    return jwt.encode({
        "sub": user.id, "tv": user.token_version, "iat": issued, "exp": issued + timedelta(hours=SESSION_HOURS),
        "iss": ISSUER, "aud": AUDIENCE,
    }, JWT_SECRET, algorithm="HS256")


def session():
    with Session.begin() as db:
        yield db


def set_scope(db, name, value):
    db.execute(text("SELECT set_config(:name, :value, true)"), {"name": f"sigeda.{name}", "value": value})


def client_ip(request: Request | None):
    if request is None or request.client is None:
        return None
    return request.client.host[:64]


def security_event(db, event, user_id=None, email=None, ip=None, **details):
    db.add(SecurityEvent(event=event, user_id=user_id, email=email, ip=ip, details=details))


@dataclass
class Account:
    id: str
    email: str
    name: str
    is_admin: bool
    must_change_password: bool


def _account(credentials, db):
    if AUTH_MODE == "oidc":
        raise HTTPException(503, "La autenticación institucional OIDC está pendiente de implementación.")
    try:
        claims = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"], audience=AUDIENCE,
                            issuer=ISSUER, options={"require": ["exp", "iat", "sub", "tv"]})
    except (AttributeError, KeyError, jwt.InvalidTokenError):
        raise HTTPException(401, "Inicie sesión para continuar.") from None
    user = db.get(User, claims["sub"])
    if user is None or not user.active or user.token_version != claims["tv"]:
        raise HTTPException(401, "La sesión ya no es válida. Inicie sesión nuevamente.")
    return Account(user.id, user.email, user.name, user.is_admin, user.must_change_password)


def pending_account(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
                    db: Annotated[Database, Depends(session)]):
    """Cuenta autenticada, aunque deba cambiar su contraseña (solo perfil, cambio y cierre)."""
    return _account(credentials, db)


def account(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
            db: Annotated[Database, Depends(session)]):
    person = _account(credentials, db)
    if person.must_change_password:
        raise HTTPException(403, "Debe cambiar su contraseña antes de continuar.")
    return person


def current_user(person: Annotated[Account, Depends(account)]):
    return person.id


def administrator(person: Annotated[Account, Depends(account)]):
    if not person.is_admin:
        raise HTTPException(403, "Se requiere una cuenta de administración.")
    return person


# --- Límite de intentos por dirección (complementa el bloqueo por cuenta) ----------------------
class RateLimiter:
    def __init__(self, limit, window):
        self.limit, self.window = limit, window
        self.events = defaultdict(deque)
        self.lock = threading.Lock()

    def hit(self, key):
        moment = time.monotonic()
        with self.lock:
            bucket = self.events[key]
            while bucket and bucket[0] < moment - self.window:
                bucket.popleft()
            if len(bucket) >= self.limit:
                raise HTTPException(429, "Demasiados intentos. Espere un minuto y vuelva a intentarlo.")
            bucket.append(moment)
            if len(self.events) > 10000:
                self.events.clear()


login_limiter = RateLimiter(limit=20, window=60)


# --- Contexto de auditoría ------------------------------------------------------------------
@dataclass
class Scope:
    db: Database
    audit_id: str
    user_id: str
    role: str
    is_admin: bool = False

    @property
    def can_correct(self):
        """Corrige lo registrado: jefatura, supervisión o administración (decisión del usuario, 15/12/2026)."""
        return self.role in CHIEF_ROLES or self.is_admin

    def require_corrector(self):
        if not self.can_correct:
            raise HTTPException(403, "Solo el jefe de comisión, el supervisor o la administración corrigen lo registrado. "
                                     "Use «Solicitar corrección» en la ficha del documento.")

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

    def require_chief(self):
        if self.role not in CHIEF_ROLES:
            raise HTTPException(403, "Se requiere el rol de jefe de comisión o de supervisor.")


# El supervisor tiene las mismas facultades que el jefe de comisión (lo reemplaza en vacaciones o licencias).
CHIEF_ROLES = ("jefe", "supervisor")


def authorized(audit_id: UUID, request: Request, person: Annotated[Account, Depends(account)],
               db: Annotated[Database, Depends(session)]):
    """Trabajo dentro de una auditoría: su comisión o la administración (que ve y corrige en todas, 15/12/2026)."""
    audit_id = str(audit_id)
    set_scope(db, "user_id", person.id)
    if person.is_admin:
        set_scope(db, "is_admin", "true")
    role = db.scalar(select(Member.role).where(Member.audit_id == audit_id, Member.user_id == person.id))
    if role is None and not person.is_admin:
        raise HTTPException(404, "Auditoría no disponible.")
    if role is None and db.scalar(select(Audit.id).where(Audit.id == audit_id)) is None:
        raise HTTPException(404, "Auditoría no disponible.")
    set_scope(db, "audit_id", audit_id)
    return Scope(db, audit_id, person.id, role or "admin", person.is_admin)


def managed(audit_id: UUID, person: Annotated[Account, Depends(account)],
            db: Annotated[Database, Depends(session)]):
    """Gestión de la auditoría y su comisión: jefatura de la comisión o administración."""
    audit_id = str(audit_id)
    set_scope(db, "user_id", person.id)
    if person.is_admin:
        set_scope(db, "is_admin", "true")
    role = db.scalar(select(Member.role).where(Member.audit_id == audit_id, Member.user_id == person.id))
    if role not in CHIEF_ROLES and not person.is_admin:
        raise HTTPException(403 if role else 404, "Solo la jefatura, la supervisión o la administración gestionan la auditoría.")
    set_scope(db, "audit_id", audit_id)
    return Scope(db, audit_id, person.id, role or "admin", person.is_admin)


def viewer(audit_id: UUID, person: Annotated[Account, Depends(account)],
           db: Annotated[Database, Depends(session)]):
    """Ficha de la auditoría: integrantes de la comisión o administración (solo metadatos y comisión)."""
    audit_id = str(audit_id)
    set_scope(db, "user_id", person.id)
    if person.is_admin:
        set_scope(db, "is_admin", "true")
    role = db.scalar(select(Member.role).where(Member.audit_id == audit_id, Member.user_id == person.id))
    if role is None and not person.is_admin:
        raise HTTPException(404, "Auditoría no disponible.")
    set_scope(db, "audit_id", audit_id)
    return Scope(db, audit_id, person.id, role or "admin", person.is_admin)
