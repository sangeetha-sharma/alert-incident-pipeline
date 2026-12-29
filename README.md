# Alert → Incident Pipeline

![CI](https://github.com/sangeetha-sharma/alert-incident-pipeline/actions/workflows/ci.yml/badge.svg)

A backend service that receives alerts from monitoring tools, removes duplicates, groups them into incidents, processes them in the background with retries, and sends notifications.

**Status:** v1.0 released.

## How it works
```mermaid
flowchart LR
    A[Monitoring tool] -->|POST /alerts| B[API]
    B -->|save as pending, reply 202| C[(Postgres)]
    D[Worker] -->|claim pending alerts| C
    D -->|save incident + notification| C
    D -->|send with retry| E[Webhook receiver]
```

## Stack
Python, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Docker Compose, pytest, GitHub Actions, Prometheus metrics.

## Run locally
```bash
docker compose up -d db
uv sync
uv run alembic upgrade head
docker compose up -d --build
```
This starts the database, API, worker and a fake webhook receiver. Then open http://localhost:8000/docs. `/health` also shows whether the database is reachable.

See the notifications arrive: `docker compose logs receiver`.

## Run tests
Tests use a separate database, `incidents_test` (create it once):
```bash
docker compose exec db createdb -U postgres incidents_test
uv run pytest
```

## API
- `POST /incidents`: create an incident (status starts as `open`)
- `GET /incidents/{id}`: get one incident (404 if missing)
- `GET /incidents?status=open`: list incidents, optionally by status
- `PATCH /incidents/{id}/status`: change the status
- `GET /incidents/{id}/timeline`: the incident's events, oldest first (404 if missing)
- `POST /alerts`: receive a batch of alerts from a monitoring tool (webhook). Needs the `X-API-Key` header, 401 if missing or wrong. The local key is `dev-api-key`; set `API_KEY` to change it.
- `GET /alerts?status=dead`: list alerts, optionally by processing status (`pending`, `processed`, `dead`). Needs the `X-API-Key` header.
- `GET /metrics`: metrics in Prometheus format. The API (port 8000) shows alerts received and alerts pending. The worker is a separate process, so it has its own page (http://localhost:8001/metrics) with alerts processed and processing time.
- Idempotent: each alert's `external_id` is stored once. Sending the same alert again still returns 202, with `"stored": 0`. The response is `{"received": n, "stored": m}`.
- Dedup: the worker adds each new `firing` alert to the open incident with the same `fingerprint` (or creates one) and adds an `alert_received` event to its timeline. At most one open incident per fingerprint (partial unique index).
- Auto-resolve: for each new `resolved` alert, the worker resolves the open incident with the same `fingerprint`, sets `resolved_at` and adds an `alert_resolved` event. If no incident is open, the alert is only stored.

Status rules: `open → acknowledged → resolved`, or `open → resolved`. Any other change returns **409 Conflict**. Each change sets `acknowledged_at` or `resolved_at`.

Each status change also writes a timeline event, in the same transaction as the change.

## Design decisions
- **Idempotency (same message → stored once):** monitoring tools retry, so the same alert can arrive twice. `alerts.external_id` is unique and the insert uses `ON CONFLICT DO NOTHING`, so a repeat is skipped and still returns 202.
- **Dedup (many alerts, one problem → one incident):** alerts with the same `fingerprint` join the open incident instead of creating new ones. A partial unique index (`WHERE status <> 'resolved'`) allows one open incident per fingerprint, so a problem that comes back later opens a new incident.
- **The database is the final safety net:** both rules are database constraints, not just Python checks. Two copies of an alert sent at the same moment still give one stored alert and one incident (tested with 2 threads).
- **Retries and dead letters:** each alert is processed in its own savepoint, so one failure doesn't affect the rest of the batch. Failed alerts are retried after 2, 4, 8 and 16 seconds. After 5 failures the status becomes `dead`, and the alert stays visible in the API.
- **Outbox for notifications:** the notification is saved in the same transaction as the incident and sent afterwards, so a crash or a broken webhook can't lose it. A notification can arrive twice, so each one carries an `id` the receiver can use to ignore repeats.
- **Postgres as the queue, not Kafka:** the project already runs Postgres, so there is no extra system to operate. The worker claims alerts with `FOR UPDATE SKIP LOCKED`, and the incident, the notification and the alert's new status are saved in one transaction. I would switch to Kafka for much higher volume, several independent consumers of the same alerts, or replaying old messages.

## Roadmap
- [x] **v0.1** Incident core: create, list and update incidents with a status state machine
- [x] **v0.2** Alert ingestion: idempotent alerts, deduplicated into incidents
- [x] **v0.3** Background processing: Postgres-based queue, retries, dead letters, outbox notifications
- [x] **v1.0** Metrics: alerts received, processed, pending, and processing time
