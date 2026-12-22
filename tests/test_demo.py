import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ASK = {"entitlement_id": 1, "reason": "Essai de la démonstration"}


@pytest.fixture
def machines():
    """Deux copies de l'application, comme chez un hébergeur qui répartit les requêtes."""
    settings = Settings(_env_file=None, database_url=None)
    with TestClient(create_app(settings)) as first, TestClient(create_app(settings)) as second:
        yield first, second


def headers(client):
    response = client.post("/auth/token", data={"username": "employee", "password": "demo"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_a_visit_continues_on_another_machine(machines):
    first, second = machines
    auth = headers(first)
    assert first.post("/requests", json=ASK, headers=auth).status_code == 201
    second.cookies = first.cookies  # même navigateur, autre machine
    assert len(second.get("/requests", headers=auth).json()) == 1
    assert second.post("/requests", json=ASK, headers=auth).status_code == 409


def test_visitors_do_not_see_each_other(machines):
    first, second = machines
    assert first.post("/requests", json=ASK, headers=headers(first)).status_code == 201
    assert second.get("/requests", headers=headers(second)).json() == []


def test_reset_and_forged_cookie(machines):
    client, _ = machines
    client.post("/requests", json=ASK, headers=headers(client))
    assert client.post("/demo/reset").status_code == 204
    assert client.get("/requests", headers=headers(client)).json() == []
    client.cookies.clear()
    response = client.get("/health", headers={"Cookie": "visite=../../autre"})
    assert response.status_code == 200
    assert "../" not in response.headers["set-cookie"]


def test_the_page_is_served(machines):
    response = machines[0].get("/")
    assert "gestion des accès" in response.text
    assert "default-src 'self'" in response.headers["content-security-policy"]
