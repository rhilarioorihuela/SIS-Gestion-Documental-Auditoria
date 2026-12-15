"""Tareas administrativas con el rol de migración.

Uso (en Docker):
    docker compose run --rm migrate python -m sigeda.cli create-admin --email ana@entidad.gob.pe --name "Ana Pérez"
    docker compose run --rm migrate python -m sigeda.cli unlock --email ana@entidad.gob.pe
    docker compose run --rm migrate python -m sigeda.cli vincular-referencias            (solo muestra la propuesta)
    docker compose run --rm migrate python -m sigeda.cli vincular-referencias --aplicar  (la registra)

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


def link_references(db, apply):
    """Cruza otra vez las referencias que la IA ya leyó en los oficios aceptados, sin volver a consultarla.

    Propone vínculos con los documentos registrados: "responde" si el citado es de la entidad (C2), "amplía el plazo"
    si el oficio es de ampliación y el citado tiene plazo, y "antecedente" en los demás casos. También copia las
    referencias leídas al campo Referencia cuando está vacío. Sin --aplicar solo muestra la propuesta.
    """
    from .oficios import find_by_number, split_cited

    drafts = db.scalars(select(m.LetterDraft).where(m.LetterDraft.status == "aceptada", m.LetterDraft.letter_id.is_not(None)))
    proposed = 0
    for draft in drafts:
        letter = db.scalar(select(m.Correspondence).where(m.Correspondence.audit_id == draft.audit_id,
                                                          m.Correspondence.id == draft.letter_id))
        if letter is None or letter.annulled:
            continue
        audit = db.get(m.Audit, letter.audit_id)
        others = list(db.scalars(select(m.Correspondence).where(
            m.Correspondence.audit_id == letter.audit_id, m.Correspondence.id != letter.id, ~m.Correspondence.annulled)))
        linked = {target for target in db.scalars(select(m.CorrespondenceLink.target_id).where(
            m.CorrespondenceLink.audit_id == letter.audit_id, m.CorrespondenceLink.source_id == letter.id))}
        with_deadline = set(db.scalars(select(m.Request.letter_id).where(m.Request.audit_id == letter.audit_id)))
        references = (draft.proposal or {}).get("references") or []
        for reference in references:
            for cited in split_cited(reference):
                target = find_by_number(others, cited)
                if target is None or target.id in linked:
                    continue
                kind = ("responde" if target.direction == "recibida"
                        else "concede_ampliacion" if letter.letter_type == "ampliacion" and target.id in with_deadline
                        else "referencia")
                linked.add(target.id)
                proposed += 1
                print(f"{audit.code} {letter.paper_code}: «{cited[:70]}» -> {target.paper_code} ({kind})")
                if apply:
                    db.add(m.CorrespondenceLink(audit_id=letter.audit_id, source_id=letter.id, target_id=target.id, kind=kind))
        if references and not letter.reference:
            print(f"{audit.code} {letter.paper_code}: Referencia <- {'; '.join(references)[:90]}…")
            if apply:
                letter.reference = "; ".join(references)[:250]
    print(f"{proposed} vínculos propuestos." + ("" if apply else " Nada se guardó: use --aplicar para registrarlos."))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sigeda.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Crea o restablece una cuenta de administración.")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    release = commands.add_parser("unlock", help="Desbloquea y reactiva una cuenta.")
    release.add_argument("--email", required=True)
    relink = commands.add_parser("vincular-referencias", help="Vincula los documentos citados en oficios ya registrados.")
    relink.add_argument("--aplicar", action="store_true", help="Registra los vínculos (sin esto, solo los muestra).")
    demo = commands.add_parser("demo-evaluacion", help="Crea un expediente ficticio para probar la evaluación con ChatGPT.")
    demo.add_argument("--como", required=True, help="Código de la auditoría cuya comisión se copia (p. ej. ADE-2026-1).")
    arguments = parser.parse_args(argv)
    with Session(create_engine(ADMIN_DATABASE_URL)) as db, db.begin():
        if arguments.command == "create-admin":
            create_admin(db, arguments.email, arguments.name)
        elif arguments.command == "vincular-referencias":
            link_references(db, arguments.aplicar)
        elif arguments.command == "demo-evaluacion":
            from .demo_evaluacion import create
            print(f"Auditoría de demostración creada: {create(db, arguments.como)}")
        else:
            unlock(db, arguments.email)


if __name__ == "__main__":
    main()
