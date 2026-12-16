from contextlib import asynccontextmanager
import logging
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .config import AUTH_MODE, DEMO_MODE, JWT_SECRET, Session, flag
from .workflow import api, audits
from . import accounts, costos, documents, holidays, imports, letters, lifecycle, oficios, respuestas, anexos, partes, cadena, evaluacion, correcciones, preguntas, reiterativo, tablero  # noqa: F401  (registran rutas)

logger = logging.getLogger("sigeda.http")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
WEAK_SECRETS = {"sigeda-local-demo-change-this-before-sharing"}


@asynccontextmanager
async def lifespan(app):
    if len(JWT_SECRET) < 32:
        raise RuntimeError("JWT_SECRET debe contener al menos 32 caracteres.")
    if not DEMO_MODE and JWT_SECRET in WEAK_SECRETS:
        raise RuntimeError("Genere un JWT_SECRET propio antes de operar fuera del modo demo (scripts/init-env.sh).")
    yield


docs = flag("API_DOCS", "true" if DEMO_MODE else "false")
app = FastAPI(title="SADE · Sistema de Auditoría de Desempeño", version="0.2.0", lifespan=lifespan,
              docs_url="/api/docs" if docs else None, redoc_url=None,
              openapi_url="/api/openapi.json" if docs else None)


@app.middleware("http")
async def observe(request: Request, call_next):
    """Registra método, ruta, estado y duración sin cuerpos, parámetros ni credenciales."""
    started = time.perf_counter()
    request_id = request.headers.get("x-request-id", "")[:64] or uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path != "/api/v1/health":
        logger.info("%s %s %s %.0fms id=%s", request.method, request.url.path, response.status_code,
                    (time.perf_counter() - started) * 1000, request_id)
    return response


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
    return {"status": "ok", "demo": DEMO_MODE, "auth_mode": AUTH_MODE, "version": app.version}


app.include_router(api)
app.include_router(accounts.router)
app.include_router(costos.router)
app.include_router(audits)
