from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_and_headers(client):
    response = client.get("/health")
    assert response.json()["status"] == "ok"
    assert response.headers["x-frame-options"] == "DENY"


def test_provider_urls_use_the_installed_driver():
    for url in ("postgres://u:p@h/db", "postgresql://u:p@h/db"):
        assert Settings(_env_file=None, database_url=url, secret_key="k" * 32).database_url == (
            "postgresql+psycopg://u:p@h/db"
        )


def test_demo_routes_exist_only_in_demo(client, app):
    expected = (200, 204) if app.state.settings.demo else (404, 404)
    assert (client.get("/").status_code, client.post("/demo/reset").status_code) == expected


def test_opening_the_page_keeps_a_recent_session(client, app, ask):
    if not app.state.settings.demo:
        return
    ask()
    client.post("/demo/reset?only_if_idle=true")
    assert ask().status_code == 409
    client.post("/demo/reset")
    assert ask().status_code == 201


def test_a_token_works_on_another_demo_instance():
    settings = Settings(_env_file=None, database_url=None)
    with TestClient(create_app(settings)) as first, TestClient(create_app(settings)) as second:
        form = {"username": "manager", "password": "demo"}
        token = first.post("/auth/token", data=form).json()["access_token"]
        assert second.get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_many_requests_at_once_all_succeed(client, login):
    headers = login("employee")
    with ThreadPoolExecutor(80) as pool:
        codes = list(pool.map(lambda _: client.get("/requests", headers=headers).status_code, range(160)))
    assert codes == [200] * 160
