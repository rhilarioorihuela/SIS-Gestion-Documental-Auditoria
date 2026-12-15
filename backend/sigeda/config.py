import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def setting(name, default=""):
    """Variable de entorno; una variable vacía (frecuente en Compose) equivale a no definida."""
    return (os.environ.get(name) or "").strip() or default


def flag(name, default="false"):
    return setting(name, default).lower() in ("1", "true", "yes", "si", "sí")


DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://sigeda_app:sigeda-dev-app@127.0.0.1:5432/sigeda"
)
ADMIN_DATABASE_URL = os.environ.get("ADMIN_DATABASE_URL", DATABASE_URL)
DEMO_MODE = flag("DEMO_MODE", "true")
# demo: cuentas sintéticas sembradas; local: cuentas administradas por SIGEDA; oidc: pendiente.
AUTH_MODE = setting("AUTH_MODE", "demo" if DEMO_MODE else "local").lower()
if AUTH_MODE not in ("demo", "local", "oidc"):
    raise RuntimeError("AUTH_MODE debe ser demo, local u oidc.")
if AUTH_MODE == "demo" and not DEMO_MODE:
    raise RuntimeError("AUTH_MODE=demo solo se permite con DEMO_MODE=true.")
JWT_SECRET = os.environ.get("JWT_SECRET", "")
SESSION_HOURS = max(1, min(24, int(os.environ.get("SESSION_HOURS", "8"))))
MAX_FAILED_LOGINS = int(os.environ.get("MAX_FAILED_LOGINS", "5"))
LOCKOUT_MINUTES = int(os.environ.get("LOCKOUT_MINUTES", "15"))
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")
CELERY_ALWAYS_EAGER = flag("CELERY_ALWAYS_EAGER")
STORAGE = Path(os.environ.get("STORAGE_DIR", "data/storage")).resolve()
# Expedientes de contratación u obra (valorizaciones) llegan en PDF de cientos de MB: se guardan completos hasta el
# límite acordado con el usuario (750 MB por archivo, para no llenar el disco del servidor).
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "750"))
MAX_UPLOAD = MAX_UPLOAD_MB * 1024 * 1024
DB_POOL_SIZE = int(os.environ.get("DB_POOL_SIZE", "10"))

engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=DB_POOL_SIZE, max_overflow=DB_POOL_SIZE,
                       pool_recycle=1800)
Session = sessionmaker(engine, expire_on_commit=False)
