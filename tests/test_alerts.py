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
    assert response.json() == {"received": 1}


def test_receive_alerts_without_key_returns_401(client):
    response = client.post("/alerts", json=NEW_ALERTS)

    assert response.status_code == 401
