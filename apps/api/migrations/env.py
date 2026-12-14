from alembic import context

import app.models  # noqa: F401 - registers tables
from app.db import Base, engine

target_metadata = Base.metadata


def run():
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()
