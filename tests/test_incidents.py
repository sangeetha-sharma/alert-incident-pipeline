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


def change_status(client, incident_id, new_status):
    return client.patch(f"/incidents/{incident_id}/status", json={"status": new_status})


def test_open_to_acknowledged_to_resolved(client):
    incident_id = client.post("/incidents", json=NEW_INCIDENT).json()["id"]

    acked = change_status(client, incident_id, "acknowledged")
    resolved = change_status(client, incident_id, "resolved")

    assert acked.status_code == 200
    assert acked.json()["acknowledged_at"] is not None
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_at"] is not None


def test_open_to_resolved_directly(client):
    incident_id = client.post("/incidents", json=NEW_INCIDENT).json()["id"]

    response = change_status(client, incident_id, "resolved")

    assert response.status_code == 200
    assert response.json()["acknowledged_at"] is None


def test_resolved_cannot_change_again_returns_409(client):
    incident_id = client.post("/incidents", json=NEW_INCIDENT).json()["id"]
    change_status(client, incident_id, "resolved")

    response = change_status(client, incident_id, "acknowledged")

    assert response.status_code == 409


def test_acknowledge_twice_returns_409(client):
    incident_id = client.post("/incidents", json=NEW_INCIDENT).json()["id"]
    change_status(client, incident_id, "acknowledged")

    response = change_status(client, incident_id, "acknowledged")

    assert response.status_code == 409


def test_change_status_of_missing_incident_returns_404(client):
    response = change_status(client, 999, "resolved")

    assert response.status_code == 404


def test_timeline_lists_status_changes_in_order(client):
    incident_id = client.post("/incidents", json=NEW_INCIDENT).json()["id"]
    change_status(client, incident_id, "acknowledged")
    change_status(client, incident_id, "resolved")

    response = client.get(f"/incidents/{incident_id}/timeline")

    assert response.status_code == 200
    messages = [event["message"] for event in response.json()]
    assert messages == ["open -> acknowledged", "acknowledged -> resolved"]


def test_timeline_of_missing_incident_returns_404(client):
    response = client.get("/incidents/999/timeline")

    assert response.status_code == 404
