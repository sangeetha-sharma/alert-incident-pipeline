from app.config import settings

NEW_ALERTS = {
    "alerts": [
        {
            "external_id": "am-1001",
            "status": "firing",
            "fingerprint": "checkout-5xx",
            "service": "checkout",
            "severity": "critical",
            "summary": "Checkout API error rate above 5%",
        }
    ]
}


def test_receive_alerts_with_key_returns_201(client):
    response = client.post(
        "/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key}
    )

    assert response.status_code == 201
    assert response.json() == {"received": 1, "stored": 1}


def test_receive_alerts_without_key_returns_401(client):
    response = client.post("/alerts", json=NEW_ALERTS)

    assert response.status_code == 401


def test_same_alert_twice_is_stored_once(client):
    headers = {"X-API-Key": settings.api_key}

    first = client.post("/alerts", json=NEW_ALERTS, headers=headers)
    second = client.post("/alerts", json=NEW_ALERTS, headers=headers)

    assert first.status_code == 201
    assert first.json() == {"received": 1, "stored": 1}
    assert second.status_code == 201
    assert second.json() == {"received": 1, "stored": 0}


def test_three_firing_alerts_give_one_incident_with_three_events(client):
    headers = {"X-API-Key": settings.api_key}
    for n in (1, 2, 3):
        alert = {**NEW_ALERTS["alerts"][0], "external_id": f"am-{n}"}
        client.post("/alerts", json={"alerts": [alert]}, headers=headers)

    incidents = client.get("/incidents").json()
    timeline = client.get(f"/incidents/{incidents[0]['id']}/timeline").json()

    assert len(incidents) == 1
    assert incidents[0]["fingerprint"] == "checkout-5xx"
    assert len(timeline) == 3
    assert [event["event_type"] for event in timeline] == ["alert_received"] * 3
