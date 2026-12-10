"""Datos de personas en mayúsculas: nombres, código CGR y carrera.

Se convierte en Python (str.upper) para tildes y eñes, sin depender de la configuración regional de PostgreSQL.
El correo no se modifica.
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def normalize(text):
    return " ".join(text.split()).upper() if text else text


def upgrade():
    connection = op.get_bind()
    users = sa.table("users", sa.column("id", sa.String), sa.column("name", sa.Text),
                     sa.column("career", sa.Text), sa.column("cgr_code", sa.Text))
    for user_id, name, career, code in connection.execute(sa.select(users.c.id, users.c.name, users.c.career, users.c.cgr_code)).all():
        values = {"name": normalize(name), "career": normalize(career), "cgr_code": code.strip().upper() if code else code}
        if values != {"name": name, "career": career, "cgr_code": code}:
            connection.execute(users.update().where(users.c.id == user_id).values(**values))


def downgrade():
    pass  # Los valores originales no se conservan; las mayúsculas son equivalentes para el negocio.
