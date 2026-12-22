import asyncio
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session

PARALLEL_REQUESTS = 20


def make_engine(url: str, **options) -> Engine:
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True, pool_size=PARALLEL_REQUESTS, max_overflow=0)

    engine = create_engine(url, **options)

    @event.listens_for(engine, "connect")
    def on_connect(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")

    return engine


class LimitRequests:
    """N'admet pas plus de requêtes que de connexions à la base ; les autres attendent leur tour.

    Sans cela, sous forte charge, les requêtes en attente d'une connexion occupent tous les fils d'exécution
    et celles qui en ont une ne peuvent plus finir. Sur SQLite, une seule requête à la fois : cela garde
    aussi le journal d'audit en ordre.
    """

    def __init__(self, app, limit: int):
        self.app = app
        self.slots = asyncio.Semaphore(limit)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        async with self.slots:
            await self.app(scope, receive, send)


def get_db(request: Request) -> Iterator[Session]:
    # En démonstration, la base est celle du visiteur (app/demo.py) ; sinon, celle de l'application.
    engine = getattr(request.state, "engine", None) or request.app.state.engine
    with Session(engine) as session:
        yield session
