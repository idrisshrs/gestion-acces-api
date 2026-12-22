from concurrent.futures import ThreadPoolExecutor

from app.config import Settings


def test_health_and_headers(client):
    response = client.get("/health")
    assert response.json()["status"] == "ok"
    assert response.headers["x-frame-options"] == "DENY"


def test_provider_urls_use_the_installed_driver():
    for url in ("postgres://u:p@h/db", "postgresql://u:p@h/db"):
        assert Settings(_env_file=None, database_url=url, secret_key="k" * 32).database_url == (
            "postgresql+psycopg://u:p@h/db"
        )


def test_demo_routes_are_absent_with_a_real_database(client):
    assert client.get("/").status_code == 404
    assert client.post("/demo/reset").status_code == 404


def test_many_requests_at_once_all_succeed(client, login):
    headers = login("employee")
    with ThreadPoolExecutor(80) as pool:
        codes = list(pool.map(lambda _: client.get("/requests", headers=headers).status_code, range(160)))
    assert codes == [200] * 160
