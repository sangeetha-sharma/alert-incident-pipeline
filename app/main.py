import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.db import check_database, get_db
from app.models import Alert, Incident, IncidentEvent
from app.schemas import (
    AlertRead,
    AlertWebhook,
    IncidentCreate,
    IncidentEventRead,
    IncidentRead,
    ProcessingStatus,
    Status,
    StatusUpdate,
)

app = FastAPI(title="Alert Incident Pipeline")
DbSession = Annotated[Session, Depends(get_db)]
ALERTS_RECEIVED = Counter("alerts_received_total", "Alerts received by POST /alerts")
ALERTS_PENDING = Gauge("alerts_pending", "Alerts waiting to be processed")
ALLOWED_TRANSITIONS = {
    "open": {"acknowledged", "resolved"},
    "acknowledged": {"resolved"},
    "resolved": set(),
}


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    if check_database():
        return {"status": "ok", "database": "ok"}

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "error", "database": "unavailable"}


@app.get("/metrics")
def metrics(db: DbSession) -> Response:
    pending = db.scalar(
        select(func.count())
        .select_from(Alert)
        .where(Alert.processing_status == "pending")
    )
    ALERTS_PENDING.set(pending)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post(
    "/incidents",
    status_code=status.HTTP_201_CREATED,
    response_model=IncidentRead,
)
def create_incident(data: IncidentCreate, db: DbSession):
    incident = Incident(**data.model_dump())
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


@app.get("/incidents/{incident_id}", response_model=IncidentRead)
def get_incident(incident_id: int, db: DbSession):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@app.get("/incidents", response_model=list[IncidentRead])
def list_incidents(db: DbSession, status: Status | None = None):
    query = select(Incident).order_by(Incident.id)
    if status is not None:
        query = query.where(Incident.status == status)
    return db.scalars(query).all()


@app.patch("/incidents/{incident_id}/status", response_model=IncidentRead)
def change_status(incident_id: int, data: StatusUpdate, db: DbSession):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    if data.status not in ALLOWED_TRANSITIONS[incident.status]:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot change status from {incident.status} to {data.status}",
        )

    old_status = incident.status
    incident.status = data.status
    now = datetime.now(UTC)
    if data.status == "acknowledged":
        incident.acknowledged_at = now
    else:
        incident.resolved_at = now

    db.add(
        IncidentEvent(
            incident_id=incident.id,
            event_type="status_changed",
            message=f"{old_status} -> {data.status}",
        )
    )
    db.commit()
    db.refresh(incident)
    return incident


@app.get("/incidents/{incident_id}/timeline", response_model=list[IncidentEventRead])
def get_incident_timeline(incident_id: int, db: DbSession):
    if db.get(Incident, incident_id) is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    query = (
        select(IncidentEvent)
        .where(IncidentEvent.incident_id == incident_id)
        .order_by(IncidentEvent.created_at, IncidentEvent.id)
    )
    return db.scalars(query).all()


def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
    if x_api_key is None or not secrets.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


@app.post(
    "/alerts",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_api_key)],
)
def receive_alerts(data: AlertWebhook, db: DbSession) -> dict[str, int]:
    rows = [alert.model_dump() for alert in data.alerts]
    query = (
        insert(Alert)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["external_id"])
        .returning(Alert)
    )
    stored_alerts = db.scalars(query).all()

    db.commit()
    ALERTS_RECEIVED.inc(len(rows))
    return {"received": len(rows), "stored": len(stored_alerts)}


@app.get(
    "/alerts",
    response_model=list[AlertRead],
    dependencies=[Depends(require_api_key)],
)
def list_alerts(db: DbSession, status: ProcessingStatus | None = None):
    query = select(Alert).order_by(Alert.id)
    if status is not None:
        query = query.where(Alert.processing_status == status)
    return db.scalars(query).all()
