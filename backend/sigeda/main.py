from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from . import models as m
from .config import DEMO_MODE, JWT_SECRET, Session
from .schemas import Login
from .security import password_hash, session, token, verify_password
from .workflow import Account, api, audits, row
from . import documents, imports


@asynccontextmanager
async def lifespan(app):
    if len(JWT_SECRET) < 32:
        raise RuntimeError("JWT_SECRET debe contener al menos 32 caracteres.")
    yield


app = FastAPI(title="SIGEDA", version="0.1.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
DUMMY_PASSWORD_HASH = password_hash("usuario-inexistente")


@app.exception_handler(IntegrityError)
def conflict(request: Request, error: IntegrityError):
    return JSONResponse(status_code=409, content={"detail": "El registro está duplicado o incumple una relación de la auditoría."})


@app.exception_handler(RequestValidationError)
def invalid(request: Request, error: RequestValidationError):
    fields = ", ".join(str(issue["loc"][-1]) for issue in error.errors())
    return JSONResponse(status_code=422, content={"detail": f"Revise los campos ingresados ({fields})."})


@api.get("/health")
def health():
    with Session.begin() as db:
        db.execute(text("SELECT 1 FROM audits LIMIT 1"))
    return {"status": "ok", "demo": DEMO_MODE}


@api.post("/auth/login")
def login(data: Login, db=Depends(session)):
    if not DEMO_MODE:
        raise HTTPException(503, "La autenticación institucional está pendiente de implementación.")
    user = db.scalar(select(m.User).where(m.User.email == data.email.lower()))
    valid = verify_password(data.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if user is None or not valid:
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    return {"token": token(user.id), "user": row(user, ("password_hash",))}


@api.get("/auth/me")
def me(user_id: Account, db=Depends(session)):
    user = db.get(m.User, user_id)
    if user is None:
        raise HTTPException(401, "La cuenta no está disponible.")
    return row(user, ("password_hash",))


app.include_router(api)
app.include_router(audits)
