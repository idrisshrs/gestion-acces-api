from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models import AuditEntry


def verify(client, headers):
    return client.get("/audit/verify", headers=headers).json()


def test_actions_and_refusals_are_logged(client, login, ask):
    demand = ask("manager").json()
    client.post(f"/requests/{demand['id']}/decision", json={"decision": "approved"}, headers=login("manager"))
    client.get("/audit", headers=login("employee"))
    entries = client.get("/audit", headers=login("auditor")).json()
    seen = {(e["actor"], e["action"], e["allowed"]) for e in entries}
    assert ("manager", "request.create", True) in seen
    assert ("manager", "request.decide", False) in seen
    assert ("employee", "audit.read", False) in seen


def test_only_auditor_and_admin_read_the_log(client, login):
    codes = {u: client.get("/audit", headers=login(u)).status_code for u in ("employee", "manager", "auditor", "admin")}
    assert codes == {"employee": 403, "manager": 403, "auditor": 200, "admin": 200}


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_tampering_is_detected(client, app, login, ask, change):
    ask()
    headers = login("auditor")
    assert verify(client, headers)["valid"]
    with Session(app.state.engine) as db:
        second = db.scalars(select(AuditEntry.id).order_by(AuditEntry.id)).all()[1]
        if change == "edit":
            db.execute(update(AuditEntry).where(AuditEntry.id == second).values(actor="admin"))
        else:
            db.execute(delete(AuditEntry).where(AuditEntry.id == second))
        db.commit()
    result = verify(client, headers)
    assert result["valid"] is False
    assert result["entries"] == 1


def test_chain_survives_concurrent_writes(client, login):
    headers = login("auditor")
    before = verify(client, headers)["entries"]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: login("employee"), range(24)))
    result = verify(client, headers)
    assert result["valid"] and result["entries"] == before + 24
