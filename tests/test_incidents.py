NEW_INCIDENT = {
    "title": "High error rate",
    "service": "checkout-api",
    "severity": "high",
    "fingerprint": "abc123",
}


def test_create_incident_returns_201(client):
    response = client.post("/incidents", json=NEW_INCIDENT)

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["status"] == "open"
    assert body["resolved_at"] is None


def test_create_incident_with_bad_severity_returns_422(client):
    response = client.post("/incidents", json={**NEW_INCIDENT, "severity": "urgent"})

    assert response.status_code == 422


def test_get_incident_returns_it(client):
    created = client.post("/incidents", json=NEW_INCIDENT).json()

    response = client.get(f"/incidents/{created['id']}")

    assert response.status_code == 200
    assert response.json()["title"] == "High error rate"


def test_get_missing_incident_returns_404(client):
    response = client.get("/incidents/999")

    assert response.status_code == 404


def test_list_incidents_filters_by_status(client):
    client.post("/incidents", json=NEW_INCIDENT)

    assert len(client.get("/incidents").json()) == 1
    assert len(client.get("/incidents?status=open").json()) == 1
    assert client.get("/incidents?status=resolved").json() == []
