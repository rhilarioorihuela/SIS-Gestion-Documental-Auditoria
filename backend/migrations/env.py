from alembic import context
from sqlalchemy import create_engine

from sigeda.config import ADMIN_DATABASE_URL
from sigeda.models import Base

with create_engine(ADMIN_DATABASE_URL).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
