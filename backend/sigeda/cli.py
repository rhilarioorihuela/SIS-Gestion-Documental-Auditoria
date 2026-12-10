"""Tareas administrativas con el rol de migración.

Uso (en Docker):
    docker compose run --rm migrate python -m sigeda.cli create-admin --email ana@entidad.gob.pe --name "Ana Pérez"
    docker compose run --rm migrate python -m sigeda.cli unlock --email ana@entidad.gob.pe

La contraseña temporal se muestra una sola vez y debe cambiarse en el primer ingreso. También puede
indicarse en la variable SIGEDA_ADMIN_PASSWORD (no la escriba en la línea de comandos).
"""

import argparse
import os
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from . import models as m
from .config import ADMIN_DATABASE_URL
from .schemas import upper_text
from .security import password_hash, password_problems, temporary_password


def create_admin(db, email, name):
    email = email.strip().lower()
    supplied = os.environ.get("SIGEDA_ADMIN_PASSWORD")
    if supplied and password_problems(supplied, email, name):
        sys.exit("SIGEDA_ADMIN_PASSWORD no cumple la política: " + "; ".join(password_problems(supplied, email, name)))
    password = supplied or temporary_password()
    user = db.scalar(select(m.User).where(m.User.email == email))
    if user is None:
        user = m.User(email=email, name=upper_text(name))
        db.add(user)
    user.is_admin, user.active, user.must_change_password = True, True, True
    user.password_hash = password_hash(password)
    user.failed_attempts, user.locked_until = 0, None
    user.token_version = (user.token_version or 0) + 1
    db.flush()
    db.add(m.SecurityEvent(event="admin_cli", user_id=user.id, email=email, details={"accion": "create-admin"}))
    print(f"Cuenta de administración lista: {email}")
    if not supplied:
        print(f"Contraseña temporal (se muestra una sola vez): {password}")
    print("Deberá cambiarla en el primer ingreso.")


def unlock(db, email):
    user = db.scalar(select(m.User).where(m.User.email == email.strip().lower()))
    if user is None:
        sys.exit("La cuenta no existe.")
    user.failed_attempts, user.locked_until, user.active = 0, None, True
    db.add(m.SecurityEvent(event="admin_cli", user_id=user.id, email=user.email, details={"accion": "unlock"}))
    print(f"Cuenta desbloqueada: {user.email}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sigeda.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Crea o restablece una cuenta de administración.")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    release = commands.add_parser("unlock", help="Desbloquea y reactiva una cuenta.")
    release.add_argument("--email", required=True)
    arguments = parser.parse_args(argv)
    with Session(create_engine(ADMIN_DATABASE_URL)) as db, db.begin():
        if arguments.command == "create-admin":
            create_admin(db, arguments.email, arguments.name)
        else:
            unlock(db, arguments.email)


if __name__ == "__main__":
    main()
