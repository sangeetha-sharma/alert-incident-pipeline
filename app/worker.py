import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Alert, Incident, IncidentEvent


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
    db.add(
        IncidentEvent(
            incident_id=incident.id,
            event_type="alert_resolved",
            message=f"{alert.external_id}: {alert.summary}",
        )
    )


BATCH_SIZE = 10
MAX_ATTEMPTS = 5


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

    for alert in alerts:
        try:
            with db.begin_nested():
                process_alert(db, alert)
                alert.processing_status = "processed"
        except Exception:  # noqa: BLE001 - any failure = retry this alert later
            alert.attempts += 1
            if alert.attempts >= MAX_ATTEMPTS:
                alert.processing_status = "dead"
            else:
                alert.next_attempt_at = now + timedelta(seconds=2**alert.attempts)

    db.commit()
    return len(alerts)


def main() -> None:
    print("Worker started")
    while True:
        with SessionLocal() as db:
            handled = process_batch(db)
        if handled:
            print(f"Processed {handled} alerts")
        else:
            time.sleep(1)


if __name__ == "__main__":
    main()
