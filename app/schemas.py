from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["critical", "high", "medium", "low"]
Status = Literal["open", "acknowledged", "resolved"]


class IncidentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    service: str = Field(min_length=1, max_length=100)
    severity: Severity
    fingerprint: str = Field(min_length=1, max_length=64)


class IncidentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    service: str
    severity: Severity
    status: Status
    fingerprint: str
    created_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None


class StatusUpdate(BaseModel):
    status: Literal["acknowledged", "resolved"]


class IncidentEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    message: str
    created_at: datetime


AlertStatus = Literal["firing", "resolved"]


class AlertIn(BaseModel):
    external_id: str = Field(min_length=1, max_length=100)
    status: AlertStatus
    fingerprint: str = Field(min_length=1, max_length=64)
    service: str = Field(min_length=1, max_length=100)
    severity: Severity
    summary: str = Field(min_length=1, max_length=200)


class AlertWebhook(BaseModel):
    alerts: list[AlertIn] = Field(min_length=1)


ProcessingStatus = Literal["pending", "processed", "dead"]


class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_id: str
    fingerprint: str
    status: AlertStatus
    processing_status: ProcessingStatus
    attempts: int
    next_attempt_at: datetime | None
