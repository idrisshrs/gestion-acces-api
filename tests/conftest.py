import os

import pytest
from fastapi.testclient import TestClient

from app import demo
from app.config import Settings
from app.main import create_app
from app.models import Base


@pytest.fixture(scope="session")
def session_client(tmp_path_factory):
    # TEST_DATABASE_URL lance les mêmes tests sur PostgreSQL. Un seul client pour toute la suite : les requêtes
    # partagent la même boucle d'événements, comme en production.
    url = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path_factory.mktemp('base') / 'test.db').as_posix()}"
    app = create_app(Settings(_env_file=None, database_url=url, secret_key="t" * 40))
    with TestClient(app) as client:
        Base.metadata.create_all(app.state.engine)
        yield client


@pytest.fixture
def app(session_client):
    return session_client.app


@pytest.fixture
def client(session_client):
    demo.fill(session_client.app.state.engine)
    return session_client


@pytest.fixture
def login(client):
    def _login(username: str) -> dict[str, str]:
        response = client.post("/auth/token", data={"username": username, "password": demo.PASSWORD})
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login


@pytest.fixture
def entitlement(client, login):
    items = client.get("/entitlements", headers=login("employee")).json()
    return {"sensitive" if item["sensitive"] else "normal": item for item in items}


@pytest.fixture
def ask(client, login, entitlement):
    def _ask(username: str = "employee", kind: str = "normal"):
        body = {"entitlement_id": entitlement[kind]["id"], "reason": "Besoin pour la clôture du mois"}
        return client.post("/requests", json=body, headers=login(username))

    return _ask
