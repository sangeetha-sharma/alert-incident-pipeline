import time
from datetime import UTC, datetime

from sqlalchemy import select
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


def process_batch(db: Session) -> int:
    query = (
        select(Alert)
        .where(Alert.processing_status == "pending")
        .order_by(Alert.id)
        .limit(BATCH_SIZE)
        .with_for_update(skip_locked=True)
    )
    alerts = db.scalars(query).all()

    for alert in alerts:
        if alert.status == "firing":
            add_to_incident(db, alert)
        elif alert.status == "resolved":
            resolve_incident(db, alert)
        alert.processing_status = "processed"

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
