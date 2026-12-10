"""Inicio de sesión local, perfil y administración de cuentas."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, update

from . import models as m, schemas as s
from .config import AUTH_MODE, LOCKOUT_MINUTES, MAX_FAILED_LOGINS, Session
from .security import (
    Account, account, administrator, check_password_policy, client_ip, login_limiter, needs_rehash, password_hash,
    pending_account, security_event, session, temporary_password, token, verify_password,
)

router = APIRouter(prefix="/api/v1")
DUMMY_PASSWORD_HASH = password_hash("usuario-inexistente")
Admin = Annotated[Account, Depends(administrator)]
Person = Annotated[Account, Depends(account)]
Pending = Annotated[Account, Depends(pending_account)]


def public(user):
    return {column.key: getattr(user, column.key) for column in user.__table__.columns
            if column.key not in m.PRIVATE_USER_FIELDS}


def persist_event(event, user_id, email, ip, **details):
    """Registra en una transacción propia: la respuesta de error revierte la transacción de la solicitud."""
    with Session.begin() as other:
        security_event(other, event, user_id, email, ip, **details)


def register_failure(user_id, email, ip):
    with Session.begin() as other:
        security_event(other, "login_fallido", user_id, email, ip)
        if user_id is None:
            return
        attempts = other.scalar(update(m.User).where(m.User.id == user_id)
                                .values(failed_attempts=m.User.failed_attempts + 1).returning(m.User.failed_attempts))
        if attempts >= MAX_FAILED_LOGINS:
            other.execute(update(m.User).where(m.User.id == user_id).values(
                failed_attempts=0, locked_until=m.now() + timedelta(minutes=LOCKOUT_MINUTES)))
            security_event(other, "cuenta_bloqueada", user_id, email, ip)


@router.post("/auth/login")
def login(data: s.Login, request: Request, db=Depends(session)):
    if AUTH_MODE == "oidc":
        raise HTTPException(503, "La autenticación institucional OIDC está pendiente de implementación.")
    ip = client_ip(request)
    login_limiter.hit(ip or "desconocido")
    email = data.email.strip().lower()
    user = db.scalar(select(m.User).where(m.User.email == email))
    valid = verify_password(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    moment = m.now()
    if user is not None and user.locked_until and user.locked_until > moment:
        persist_event("login_bloqueado", user.id, email, ip)
        raise HTTPException(423, "La cuenta está bloqueada temporalmente por intentos fallidos. Intente más tarde.")
    if user is None or not valid or not user.active:
        register_failure(user.id if user is not None and user.active else None, email[:250], ip)
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    user = db.scalar(select(m.User).where(m.User.id == user.id).with_for_update())
    user.failed_attempts, user.locked_until, user.last_login = 0, None, moment
    if needs_rehash(user.password_hash):
        user.password_hash = password_hash(data.password)
    security_event(db, "login_exitoso", user.id, email, ip)
    return {"token": token(user), "user": public(user)}


@router.get("/auth/me")
def me(person: Pending, db=Depends(session)):
    return public(db.get(m.User, person.id))


@router.post("/auth/password")
def change_password(data: s.PasswordChange, person: Pending, request: Request, db=Depends(session)):
    user = db.scalar(select(m.User).where(m.User.id == person.id).with_for_update())
    if not verify_password(data.current, user.password_hash):
        persist_event("cambio_clave_rechazado", user.id, user.email, client_ip(request))
        raise HTTPException(422, "La contraseña actual no es correcta.")
    if data.current == data.new:
        raise HTTPException(422, "La nueva contraseña debe ser distinta de la actual.")
    check_password_policy(data.new, user.email, user.name)
    user.password_hash = password_hash(data.new)
    user.must_change_password = False
    user.password_changed = m.now()
    user.token_version += 1
    security_event(db, "clave_cambiada", user.id, user.email, client_ip(request))
    return {"token": token(user), "user": public(user)}


@router.post("/auth/logout")
def logout(person: Pending, request: Request, db=Depends(session)):
    """Revoca todas las sesiones activas de la cuenta."""
    user = db.scalar(select(m.User).where(m.User.id == person.id).with_for_update())
    user.token_version += 1
    security_event(db, "logout", user.id, user.email, client_ip(request))
    return {"status": "ok"}


# --- Administración de cuentas ---------------------------------------------------------------
def cgr_taken(db, code, excluding=None):
    query = select(m.User.id).where(func.upper(m.User.cgr_code) == code.upper())
    if excluding:
        query = query.where(m.User.id != excluding)
    return db.scalar(query) is not None


@router.get("/people")
def people(person: Person, db=Depends(session)):
    """Personas habilitadas para conformar comisiones (sin datos personales)."""
    records = db.scalars(select(m.User).where(m.User.active, m.User.cgr_code.is_not(None)).order_by(m.User.name))
    return [{"id": user.id, "name": user.name, "email": user.email, "cgr_code": user.cgr_code, "career": user.career}
            for user in records]


@router.get("/admin/users")
def users(admin: Admin, db=Depends(session)):
    # Las membresías están protegidas por RLS por auditoría; aquí solo se exponen datos de cuenta.
    return [public(user) for user in db.scalars(select(m.User).order_by(m.User.name))]


@router.post("/admin/users", status_code=201)
def create_user(data: s.UserInput, admin: Admin, request: Request, db=Depends(session)):
    email = data.email.lower()
    if db.scalar(select(m.User.id).where(m.User.email == email)):
        raise HTTPException(409, "Ya existe una cuenta con ese correo.")
    temporary = data.password or temporary_password()
    if data.password:
        check_password_policy(data.password, email, data.name)
    person = data.model_dump(include={"cgr_code", "career", "birth_date", "phone"})
    if person["cgr_code"] and cgr_taken(db, person["cgr_code"]):
        raise HTTPException(409, "Ya existe una persona con ese código CGR.")
    user = m.User(email=email, name=data.name, is_admin=data.is_admin, password_hash=password_hash(temporary),
                  must_change_password=True, **person)
    db.add(user)
    db.flush()
    security_event(db, "cuenta_creada", user.id, email, client_ip(request), by=admin.id, is_admin=data.is_admin)
    return {"user": public(user), "temporary_password": None if data.password else temporary}


@router.put("/admin/users/{user_id}")
def update_user(user_id: str, data: s.UserEdit, admin: Admin, request: Request, db=Depends(session)):
    user = db.scalar(select(m.User).where(m.User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(404, "La cuenta no existe.")
    values = data.model_dump(exclude_unset=True)
    for key in ("name", "is_admin", "active"):
        if values.get(key, "") is None:
            values.pop(key)
    active, is_admin = values.get("active", user.active), values.get("is_admin", user.is_admin)
    if values.get("cgr_code") and cgr_taken(db, values["cgr_code"], user.id):
        raise HTTPException(409, "Ya existe una persona con ese código CGR.")
    if user.id == admin.id and (not active or not is_admin):
        raise HTTPException(422, "No puede desactivar su propia cuenta ni retirar su propio rol de administración.")
    if user.is_admin and not is_admin or user.active and not active:
        remaining = db.scalar(select(func.count()).select_from(m.User).where(
            m.User.is_admin, m.User.active, m.User.id != user.id,
        ))
        if user.is_admin and remaining == 0:
            raise HTTPException(422, "Debe existir al menos otra cuenta de administración activa.")
    changes = {key: value for key, value in values.items() if getattr(user, key) != value}
    for key, value in changes.items():
        setattr(user, key, value)
    if "active" in changes or "is_admin" in changes:
        user.token_version += 1
    if changes.get("active") is True:
        user.failed_attempts, user.locked_until = 0, None
    security_event(db, "cuenta_actualizada", user.id, user.email, client_ip(request), by=admin.id,
                   changes=sorted(changes))
    return public(user)


@router.post("/admin/users/{user_id}/reset-password")
def reset_password(user_id: str, admin: Admin, request: Request, db=Depends(session)):
    user = db.scalar(select(m.User).where(m.User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(404, "La cuenta no existe.")
    temporary = temporary_password()
    user.password_hash = password_hash(temporary)
    user.must_change_password = True
    user.failed_attempts, user.locked_until = 0, None
    user.token_version += 1
    security_event(db, "clave_restablecida", user.id, user.email, client_ip(request), by=admin.id)
    return {"user": public(user), "temporary_password": temporary}


@router.get("/admin/security-events")
def security_events(admin: Admin, db=Depends(session), limit: int = 200):
    records = db.scalars(select(m.SecurityEvent).order_by(m.SecurityEvent.created.desc()).limit(max(1, min(limit, 1000))))
    return [{column.key: getattr(record, column.key) for column in record.__table__.columns} for record in records]
