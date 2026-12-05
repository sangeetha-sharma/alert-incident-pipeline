from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import check_database, get_db
from app.models import Incident
from app.schemas import IncidentCreate, IncidentRead, Status

app = FastAPI(title="Alert Incident Pipeline")
DbSession = Annotated[Session, Depends(get_db)]


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    if check_database():
        return {"status": "ok", "database": "ok"}

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "error", "database": "unavailable"}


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
