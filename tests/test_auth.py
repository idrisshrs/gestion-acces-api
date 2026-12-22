from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import User


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_login_and_me(client, login):
    assert client.get("/me", headers=login("manager")).json()["role"] == "manager"


@pytest.mark.parametrize("username", ["employee", "nobody", "nul\x00"])
def test_wrong_credentials_give_the_same_answer(client, username):
    response = client.post("/auth/token", data={"username": username, "password": "faux"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Identifiant ou mot de passe incorrect"


def test_no_token(client):
    assert client.get("/me").status_code == 401


def test_forged_and_expired_tokens(client, app):
    later, past = datetime.now(UTC) + timedelta(minutes=5), datetime.now(UTC) - timedelta(minutes=5)
    secret = app.state.settings.secret_key
    for claims, key, algorithm in [
        ({"sub": "1", "exp": later}, "x" * 40, "HS256"),
        ({"sub": "1", "exp": past}, secret, "HS256"),
        ({"sub": "1"}, secret, "HS256"),
        ({"sub": "abc", "exp": later}, secret, "HS256"),
        ({"sub": "1", "exp": later}, None, "none"),
    ]:
        assert client.get("/me", headers=bearer(jwt.encode(claims, key, algorithm=algorithm))).status_code == 401


def test_disabled_account_loses_access_at_once(client, app, login):
    headers = login("employee")
    with Session(app.state.engine) as db:
        db.execute(update(User).where(User.username == "employee").values(active=False))
        db.commit()
    assert client.get("/me", headers=headers).status_code == 401
    assert client.post("/auth/token", data={"username": "employee", "password": "demo"}).status_code == 401


def test_a_real_database_requires_a_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(_env_file=None, database_url="postgresql://localhost/x", secret_key=None)


def test_only_known_accounts_are_logged(client, login):
    client.post("/auth/token", data={"username": "MonMotDePasse!", "password": "x"})
    client.post("/auth/token", data={"username": "employee", "password": "x"})
    entries = client.get("/audit", headers=login("auditor")).json()
    assert [(e["actor"], e["allowed"]) for e in entries] == [("auditor", True), ("employee", False)]
