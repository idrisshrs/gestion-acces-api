"""Démonstration en ligne : chaque visiteur reçoit sa propre base SQLite, gardée une heure.

L'hébergeur peut répondre à deux requêtes depuis deux machines différentes. La base du visiteur est donc
relue avant chaque requête et enregistrée après, dans un cache partagé (en mémoire quand on lance le projet chez soi).

Ce cache peut rendre une ancienne valeur juste après une écriture. Chaque version est donc écrite sous une nouvelle clé,
et le cookie du visiteur dit laquelle lire : une version est soit la bonne, soit pas encore arrivée.
"""

import asyncio
import re
import secrets
import sqlite3
from base64 import b64decode, b64encode
from functools import lru_cache

from sqlalchemy import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from vercel.cache import AsyncRuntimeCache

from app.db import make_engine
from app.models import Base, Entitlement, Role, User
from app.security import passwords

PASSWORD = "demo"  # noqa: S105  (comptes publics de la démonstration, données d'exemple)
ENTITLEMENTS = [
    ("Comptabilité, lecture", "Consulter les factures et les exports", False),
    ("Dépôt de code, écriture", "Pousser du code sur les dépôts de l'équipe", False),
    ("Base de production", "Se connecter à la base de données de production", True),
]
COOKIE = "visite"
DURATION = 3600
WITHOUT_DATABASE = ("/static/", "/docs", "/openapi.json")


@lru_cache
def password_hash() -> str:
    return passwords.hash(PASSWORD)


def fill(engine: Engine) -> None:
    """Remplace tout le contenu par les données d'exemple."""
    with Session(engine) as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.add_all(User(username=role.value, password_hash=password_hash(), role=role) for role in Role)
        db.add_all(Entitlement(name=n, description=d, sensitive=s) for n, d, s in ENTITLEMENTS)
        db.commit()


def open_database(content: bytes | None) -> tuple[sqlite3.Connection, Engine]:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    if content:
        connection.deserialize(content)
    return connection, make_engine("sqlite://", creator=lambda: connection, poolclass=StaticPool)


@lru_cache
def new_database() -> bytes:
    connection, engine = open_database(None)
    Base.metadata.create_all(engine)
    fill(engine)
    content = connection.serialize()
    engine.dispose()
    return content


class VisitorDatabase:
    def __init__(self, app):
        self.app = app
        self.store = AsyncRuntimeCache(namespace="demo")
        self.turn = asyncio.Lock()

    async def load(self, visit: str, version: int) -> bytes | None:
        for _ in range(20):
            if saved := await self.store.get(f"{visit}.{version}"):
                return b64decode(saved)
            await asyncio.sleep(0.1)
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/" or scope["path"].startswith(WITHOUT_DATABASE):
            return await self.app(scope, receive, send)

        cookie = re.fullmatch(r"([0-9a-f]{32})\.(\d{1,6})", Request(scope).cookies.get(COOKIE, ""))
        async with self.turn:
            before = await self.load(cookie[1], int(cookie[2])) if cookie else None
            visit, version = (cookie[1], int(cookie[2])) if before else (secrets.token_hex(16), 0)
            before = before or new_database()
            connection, engine = open_database(before)
            scope.setdefault("state", {})["engine"] = engine

            async def save_then_send(message):
                if message["type"] == "http.response.start":
                    after = connection.serialize()
                    if after != before or version == 0:
                        key = f"{visit}.{version + 1}"
                        await self.store.set(key, b64encode(after).decode(), {"ttl": DURATION})
                        cookie = f"{COOKIE}={key}; Max-Age={DURATION}; Path=/; HttpOnly; SameSite=Lax"
                        MutableHeaders(scope=message).append("Set-Cookie", cookie)
                await send(message)

            try:
                await self.app(scope, receive, save_then_send)
            finally:
                engine.dispose()
