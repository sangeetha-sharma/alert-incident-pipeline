from concurrent.futures import ThreadPoolExecutor

import httpx
from prometheus_client import REGISTRY
from sqlalchemy import select, update

from app.config import settings
from app.models import Alert, Notification
from app.worker import process_batch, send_notifications
from tests.conftest import TestingSessionLocal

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


def run_worker():
    with TestingSessionLocal() as session:
        process_batch(session)


def test_receive_alerts_with_key_returns_202(client):
    response = client.post(
        "/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key}
    )

    assert response.status_code == 202
    assert response.json() == {"received": 1, "stored": 1}


def test_receive_alerts_without_key_returns_401(client):
    response = client.post("/alerts", json=NEW_ALERTS)

    assert response.status_code == 401


def test_same_alert_twice_is_stored_once(client):
    headers = {"X-API-Key": settings.api_key}

    first = client.post("/alerts", json=NEW_ALERTS, headers=headers)
    second = client.post("/alerts", json=NEW_ALERTS, headers=headers)

    assert first.status_code == 202
    assert first.json() == {"received": 1, "stored": 1}
    assert second.status_code == 202
    assert second.json() == {"received": 1, "stored": 0}


def test_alert_is_saved_as_pending_and_no_incident_yet(client):
    response = client.post(
        "/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key}
    )

    with TestingSessionLocal() as session:
        alert = session.scalar(select(Alert))

    assert response.status_code == 202
    assert alert.processing_status == "pending"
    assert client.get("/incidents").json() == []


def test_three_firing_alerts_give_one_incident_with_three_events(client):
    headers = {"X-API-Key": settings.api_key}

    for n in (1, 2, 3):
        alert = {**NEW_ALERTS["alerts"][0], "external_id": f"am-{n}"}
        client.post("/alerts", json={"alerts": [alert]}, headers=headers)
    run_worker()

    incidents = client.get("/incidents").json()
    timeline = client.get(f"/incidents/{incidents[0]['id']}/timeline").json()

    assert len(incidents) == 1
    assert incidents[0]["fingerprint"] == "checkout-5xx"
    assert len(timeline) == 3
    assert [event["event_type"] for event in timeline] == ["alert_received"] * 3


def test_resolved_alert_resolves_open_incident(client):
    headers = {"X-API-Key": settings.api_key}
    firing = NEW_ALERTS["alerts"][0]
    resolved = {**firing, "external_id": "am-1002", "status": "resolved"}

    client.post("/alerts", json={"alerts": [firing]}, headers=headers)
    client.post("/alerts", json={"alerts": [resolved]}, headers=headers)
    run_worker()

    incidents = client.get("/incidents").json()
    timeline = client.get(f"/incidents/{incidents[0]['id']}/timeline").json()

    assert len(incidents) == 1
    assert incidents[0]["status"] == "resolved"
    assert incidents[0]["resolved_at"] is not None
    assert [event["event_type"] for event in timeline] == [
        "alert_received",
        "alert_resolved",
    ]


def test_same_alert_sent_at_same_time_gives_one_incident(client):
    headers = {"X-API-Key": settings.api_key}

    def send(_):
        return client.post("/alerts", json=NEW_ALERTS, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, range(2)))
    run_worker()

    incidents = client.get("/incidents").json()
    timeline = client.get(f"/incidents/{incidents[0]['id']}/timeline").json()

    assert [response.status_code for response in responses] == [202, 202]
    assert sum(response.json()["stored"] for response in responses) == 1
    assert len(incidents) == 1
    assert len(timeline) == 1


def fail(db, alert):
    raise RuntimeError("forced failure")


def get_alert():
    with TestingSessionLocal() as session:
        return session.scalar(select(Alert))


def make_due_now():
    with TestingSessionLocal() as session:
        session.execute(update(Alert).values(next_attempt_at=None))
        session.commit()


def test_failing_alert_retries_then_goes_dead(client, monkeypatch):
    monkeypatch.setattr("app.worker.add_to_incident", fail)
    client.post("/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key})

    run_worker()
    alert = get_alert()
    assert alert.processing_status == "pending"
    assert alert.attempts == 1
    assert alert.next_attempt_at is not None

    run_worker()
    assert get_alert().attempts == 1

    for _ in range(4):
        make_due_now()
        run_worker()

    alert = get_alert()
    assert alert.processing_status == "dead"
    assert alert.attempts == 5
    assert client.get("/incidents").json() == []


def test_dead_alert_is_listed_with_status_dead(client, monkeypatch):
    monkeypatch.setattr("app.worker.add_to_incident", fail)
    headers = {"X-API-Key": settings.api_key}
    client.post("/alerts", json=NEW_ALERTS, headers=headers)

    for _ in range(5):
        make_due_now()
        run_worker()

    dead = client.get("/alerts", params={"status": "dead"}, headers=headers)
    pending = client.get("/alerts", params={"status": "pending"}, headers=headers)

    assert dead.status_code == 200
    assert [alert["external_id"] for alert in dead.json()] == ["am-1001"]
    assert dead.json()[0]["attempts"] == 5
    assert pending.json() == []


def test_new_incident_creates_pending_notification(client):
    client.post("/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key})
    run_worker()

    with TestingSessionLocal() as session:
        notifications = session.scalars(select(Notification)).all()

    assert [(n.event, n.status) for n in notifications] == [
        ("incident_opened", "pending")
    ]


def run_sender():
    with TestingSessionLocal() as session:
        send_notifications(session)


def get_notification():
    with TestingSessionLocal() as session:
        return session.scalar(select(Notification))


def broken_webhook(notification):
    raise httpx.ConnectError("receiver down")


def test_pending_notification_is_sent(client, monkeypatch):
    sent = []
    monkeypatch.setattr("app.worker.send_notification", sent.append)
    client.post("/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key})
    run_worker()
    run_sender()

    assert len(sent) == 1
    assert get_notification().status == "sent"


def test_failed_notification_is_retried_later(client, monkeypatch):
    monkeypatch.setattr("app.worker.send_notification", broken_webhook)
    client.post("/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key})
    run_worker()
    run_sender()

    notification = get_notification()
    assert notification.status == "pending"
    assert notification.attempts == 1
    assert notification.next_attempt_at is not None


def test_resolved_incident_creates_second_notification(client):
    firing = NEW_ALERTS["alerts"][0]
    resolved = {**firing, "external_id": "am-1002", "status": "resolved"}
    client.post(
        "/alerts",
        json={"alerts": [firing, resolved]},
        headers={"X-API-Key": settings.api_key},
    )
    run_worker()

    with TestingSessionLocal() as session:
        events = session.scalars(
            select(Notification.event).order_by(Notification.id)
        ).all()

    assert events == ["incident_opened", "incident_resolved"]


def test_metrics_show_received_and_pending_alerts(client):
    before = REGISTRY.get_sample_value("alerts_received_total")
    client.post("/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key})

    response = client.get("/metrics")

    assert response.status_code == 200
    assert f"alerts_received_total {before + 1}" in response.text
    assert "alerts_pending 1.0" in response.text


def test_worker_counts_processed_alerts(client):
    before = REGISTRY.get_sample_value("alerts_processed_total")
    client.post("/alerts", json=NEW_ALERTS, headers={"X-API-Key": settings.api_key})

    run_worker()

    assert REGISTRY.get_sample_value("alerts_processed_total") == before + 1
