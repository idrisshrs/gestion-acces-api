from concurrent.futures import ThreadPoolExecutor

import pytest


def decide(client, headers, request_id, decision="approved"):
    return client.post(f"/requests/{request_id}/decision", json={"decision": decision}, headers=headers)


def test_full_cycle(client, login, ask):
    demand = ask().json()
    assert demand["status"] == "pending"

    approved = decide(client, login("manager"), demand["id"])
    assert approved.status_code == 200
    assert approved.json()["decided_by"]["username"] == "manager"

    grants = client.get("/grants", headers=login("employee")).json()
    assert [g["entitlement"]["id"] for g in grants] == [demand["entitlement"]["id"]]

    assert client.delete(f"/grants/{grants[0]['id']}", headers=login("admin")).status_code == 204
    assert client.get("/grants", headers=login("employee")).json() == []
    assert ask().status_code == 201


def test_rejection_gives_no_access(client, login, ask):
    assert decide(client, login("manager"), ask().json()["id"], "rejected").json()["status"] == "rejected"
    assert client.get("/grants", headers=login("employee")).json() == []


def test_nobody_approves_their_own_request(client, login, ask):
    response = decide(client, login("manager"), ask("manager").json()["id"])
    assert response.status_code == 403
    assert "propre demande" in response.json()["detail"]


def test_sensitive_access_needs_an_admin(client, login, ask):
    demand = ask(kind="sensitive").json()
    assert decide(client, login("manager"), demand["id"]).status_code == 403
    assert decide(client, login("admin"), demand["id"]).status_code == 200


@pytest.mark.parametrize("username", ["employee", "auditor"])
def test_roles_that_cannot_decide(client, login, ask, username):
    assert decide(client, login(username), ask().json()["id"]).status_code == 403


def test_only_an_admin_revokes_or_creates(client, login):
    for username in ("employee", "manager", "auditor"):
        headers = login(username)
        assert client.delete("/grants/1", headers=headers).status_code == 403
        body = {"name": "Wiki", "description": "Lire le wiki interne"}
        assert client.post("/entitlements", json=body, headers=headers).status_code == 403
    assert client.post("/entitlements", json=body, headers=login("admin")).status_code == 201
    assert client.post("/entitlements", json=body, headers=login("admin")).status_code == 409


def test_an_employee_only_sees_their_own_data(client, login, ask):
    demand = ask("manager").json()
    decide(client, login("admin"), demand["id"])
    ask("employee")
    assert {r["user"]["username"] for r in client.get("/requests", headers=login("employee")).json()} == {"employee"}
    assert client.get("/grants", headers=login("employee")).json() == []
    assert len(client.get("/requests", headers=login("manager")).json()) == 2


def test_duplicates_and_repeated_decisions(client, login, ask):
    demand = ask().json()
    assert ask().status_code == 409
    assert decide(client, login("manager"), demand["id"]).status_code == 200
    assert decide(client, login("admin"), demand["id"], "rejected").status_code == 409
    assert ask().status_code == 409


def test_unknown_objects_and_bad_input(client, login):
    headers = login("admin")
    assert decide(client, headers, 9999).status_code == 404
    assert client.delete("/grants/9999", headers=headers).status_code == 404
    assert (
        client.post("/requests", json={"entitlement_id": 9999, "reason": "Pour voir"}, headers=headers).status_code
        == 404
    )
    assert client.post("/requests", json={"entitlement_id": 1, "reason": "   "}, headers=headers).status_code == 422
    assert decide(client, headers, 1, "pending").status_code == 422
    assert client.get("/requests?limit=1000", headers=headers).status_code == 422


def test_values_the_database_cannot_store_are_rejected(client, login):
    headers, huge = login("admin"), 10**30
    assert decide(client, headers, huge).status_code == 422
    assert client.delete(f"/grants/{huge}", headers=headers).status_code == 422
    assert client.get(f"/audit?offset={huge}", headers=headers).status_code == 422
    for body in ({"entitlement_id": huge, "reason": "Trop grand"}, {"entitlement_id": 1, "reason": "nul \x00 dedans"}):
        assert client.post("/requests", json=body, headers=headers).status_code == 422


def test_concurrent_decisions_have_one_winner(client, login, ask):
    demand = ask().json()
    headers = [login("manager"), login("admin")] * 4
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda h: decide(client, h, demand["id"]).status_code, headers))
    assert sorted(codes) == [200] + [409] * 7
    assert len(client.get("/grants", headers=login("employee")).json()) == 1


def test_concurrent_requests_create_one(client, login, entitlement):
    headers, body = (
        login("employee"),
        {"entitlement_id": entitlement["normal"]["id"], "reason": "Envoi en double"},
    )
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: client.post("/requests", json=body, headers=headers).status_code, range(8)))
    assert sorted(codes) == [201] + [409] * 7
