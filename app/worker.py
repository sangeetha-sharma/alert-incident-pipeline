import time
from datetime import UTC, datetime, timedelta

import httpx
from prometheus_client import Counter, Histogram, start_http_server
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import Alert, Incident, IncidentEvent, Notification


def add_to_incident(db: Session, alert: Alert) -> None:
    incident = db.scalar(
        select(Incident).where(
            Incident.fingerprint == alert.fingerprint,
            Incident.status != "resolved",
        )
    )
    if incident is None:
        incident = Incident(
            title=alert.summary,
            service=alert.service,
            severity=alert.severity,
            fingerprint=alert.fingerprint,
        )
        db.add(incident)
        db.flush()
        db.add(Notification(incident_id=incident.id, event="incident_opened"))

    db.add(
        IncidentEvent(
            incident_id=incident.id,
            event_type="alert_received",
            message=f"{alert.external_id}: {alert.summary}",
        )
    )


def resolve_incident(db: Session, alert: Alert) -> None:
    incident = db.scalar(
        select(Incident).where(
            Incident.fingerprint == alert.fingerprint,
            Incident.status != "resolved",
        )
    )
    if incident is None:
        return

    incident.status = "resolved"
    incident.resolved_at = datetime.now(UTC)
    db.add(Notification(incident_id=incident.id, event="incident_resolved"))
    db.add(
        IncidentEvent(
            incident_id=incident.id,
            event_type="alert_resolved",
            message=f"{alert.external_id}: {alert.summary}",
        )
    )


BATCH_SIZE = 10
MAX_ATTEMPTS = 5
ALERTS_PROCESSED = Counter("alerts_processed_total", "Alerts processed by the worker")
PROCESSING_SECONDS = Histogram(
    "alert_processing_seconds", "Time to process one alert, in seconds"
)


def process_alert(db: Session, alert: Alert) -> None:
    if alert.status == "firing":
        add_to_incident(db, alert)
    elif alert.status == "resolved":
        resolve_incident(db, alert)


def process_batch(db: Session) -> int:
    now = datetime.now(UTC)
    query = (
        select(Alert)
        .where(
            Alert.processing_status == "pending",
            or_(Alert.next_attempt_at.is_(None), Alert.next_attempt_at <= now),
        )
        .order_by(Alert.id)
        .limit(BATCH_SIZE)
        .with_for_update(skip_locked=True)
    )
    alerts = db.scalars(query).all()
    processed = 0
    for alert in alerts:
        try:
            with PROCESSING_SECONDS.time(), db.begin_nested():
                process_alert(db, alert)
                alert.processing_status = "processed"
            processed += 1
        except Exception:  # noqa: BLE001 - any failure = retry this alert later
            alert.attempts += 1
            if alert.attempts >= MAX_ATTEMPTS:
                alert.processing_status = "dead"
            else:
                alert.next_attempt_at = now + timedelta(seconds=2**alert.attempts)

    db.commit()
    ALERTS_PROCESSED.inc(processed)
    return len(alerts)


def send_notification(notification: Notification) -> None:
    response = httpx.post(
        settings.webhook_url,
        json={
            "id": notification.id,
            "incident_id": notification.incident_id,
            "event": notification.event,
        },
        timeout=5,
    )
    response.raise_for_status()


def send_notifications(db: Session) -> int:
    now = datetime.now(UTC)
    query = (
        select(Notification)
        .where(
            Notification.status == "pending",
            or_(
                Notification.next_attempt_at.is_(None),
                Notification.next_attempt_at <= now,
            ),
        )
        .order_by(Notification.id)
        .limit(BATCH_SIZE)
        .with_for_update(skip_locked=True)
    )
    notifications = db.scalars(query).all()

    for notification in notifications:
        try:
            send_notification(notification)
            notification.status = "sent"
        except httpx.HTTPError:
            notification.attempts += 1
            if notification.attempts >= MAX_ATTEMPTS:
                notification.status = "dead"
            else:
                notification.next_attempt_at = now + timedelta(
                    seconds=2**notification.attempts
                )

    db.commit()
    return len(notifications)


def main() -> None:
    print("Worker started")
    start_http_server(8001)
    while True:
        with SessionLocal() as db:
            handled = process_batch(db)
            notified = send_notifications(db)
        if handled:
            print(f"Processed {handled} alerts")
        if notified:
            print(f"Handled {notified} notifications")
        if not handled and not notified:
            time.sleep(1)


if __name__ == "__main__":
    main()
