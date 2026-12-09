from decimal import Decimal

API = {"X-API-Key": "test-secret"}


def create_account(client, name, opening_balance):
    response = client.post("/api/v1/accounts", headers=API, json={
        "owner_reference": f"customer-{name}", "display_name": name,
        "currency_code": "USD", "opening_balance": str(opening_balance),
    })
    assert response.status_code == 201, response.text
    return response.json()


def payload(source, destination, amount="35.50"):
    return {"source_account_id": source, "destination_account_id": destination,
            "amount": amount, "currency_code": "USD", "reference": "test transfer"}


def test_health_is_public_and_business_api_requires_key(client):
    assert client.get("/health").status_code == 200
    response = client.post("/api/v1/accounts", json={
        "owner_reference": "customer-unauth", "display_name": "Unauth",
        "currency_code": "USD", "opening_balance": "10.00",
    })
    assert response.status_code == 401


def test_transfer_ledger_and_reconciliation(client):
    source = create_account(client, "Source", "100.00")
    destination = create_account(client, "Destination", "10.00")
    result = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "transfer-001"},
        json=payload(source["id"], destination["id"]))
    assert result.status_code == 200, result.text
    assert result.json()["replayed"] is False
    assert client.get(f"/api/v1/accounts/{source['id']}", headers=API).json()["balance"] == "64.50"
    assert client.get(f"/api/v1/accounts/{destination['id']}", headers=API).json()["balance"] == "45.50"
    debits = client.get(f"/api/v1/accounts/{source['id']}/statement", headers=API).json()
    credits = client.get(f"/api/v1/accounts/{destination['id']}/statement", headers=API).json()
    assert debits[0]["entry_type"] == "DEBIT" and credits[0]["entry_type"] == "CREDIT"
    assert Decimal(debits[0]["amount"]) == Decimal(credits[0]["amount"])
    check = client.post(f"/api/v1/admin/accounts/{source['id']}/reconciliation",
                        headers=API).json()
    assert check["matches"] is True


def test_idempotent_replay_does_not_post_twice(client):
    source = create_account(client, "Source", "100.00")
    destination = create_account(client, "Destination", "0.00")
    request = payload(source["id"], destination["id"])
    first = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "same-key"}, json=request)
    second = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "same-key"}, json=request)
    assert first.status_code == second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert second.json()["replayed"] is True
    assert len(client.get(f"/api/v1/accounts/{source['id']}/statement",
                          headers=API).json()) == 1


def test_idempotency_payload_conflict(client):
    source = create_account(client, "Source", "100.00")
    destination = create_account(client, "Destination", "0.00")
    client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "reuse-key"},
        json=payload(source["id"], destination["id"], "10.00"))
    response = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "reuse-key"},
        json=payload(source["id"], destination["id"], "20.00"))
    assert response.status_code == 409


def test_insufficient_funds_roll_back(client):
    source = create_account(client, "Source", "5.00")
    destination = create_account(client, "Destination", "0.00")
    response = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "too-much"},
        json=payload(source["id"], destination["id"], "10.00"))
    assert response.status_code == 409
    assert client.get(f"/api/v1/accounts/{source['id']}/statement", headers=API).json() == []


def test_currency_mismatch_and_missing_account(client):
    source = create_account(client, "Source", "100.00")
    eur = client.post("/api/v1/accounts", headers=API, json={
        "owner_reference": "customer-eur", "display_name": "Euro",
        "currency_code": "EUR", "opening_balance": "5.00",
    }).json()
    mismatch = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "currency-mismatch"},
        json=payload(source["id"], eur["id"], "1.00"))
    assert mismatch.status_code == 422
    missing = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "missing-account"},
        json={**payload("missing-source", eur["id"], "1.00"), "currency_code": "EUR"})
    assert missing.status_code == 404


def test_committed_transfer_creates_outbox_event(client):
    source = create_account(client, "Source", "50.00")
    destination = create_account(client, "Destination", "0.00")
    result = client.post("/api/v1/transfers",
        headers={**API, "Idempotency-Key": "outbox-test"},
        json=payload(source["id"], destination["id"], "5.00"))
    assert result.status_code == 200
    events = client.get("/api/v1/admin/outbox", headers=API).json()
    assert len(events) == 1 and events[0]["event_type"] == "TRANSFER_POSTED"
