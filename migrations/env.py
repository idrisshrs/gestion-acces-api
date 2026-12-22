from alembic import context

from app.config import Settings
from app.db import make_engine
from app.models import Base

settings = Settings()
if settings.demo:
    raise SystemExit("DATABASE_URL n'est pas défini : rien à migrer.")

with make_engine(settings.database_url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
    connection.commit()
