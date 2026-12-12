# Alert → Incident Pipeline

![CI](https://github.com/sangeetha-sharma/alert-incident-pipeline/actions/workflows/ci.yml/badge.svg)

A backend service that receives alerts from monitoring tools, removes duplicates, groups them into incidents, processes them in the background with retries, sends notifications, writes AI summaries of resolved incidents, and exposes metrics.

**Status:** in progress

## Stack
Python, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Docker Compose, pytest, GitHub Actions, Prometheus.

## Run locally
```bash
uv sync
docker compose up -d
uv run alembic upgrade head
uv run fastapi dev app/main.py
```
Then open http://localhost:8000/docs. `/health` also shows whether the database is reachable.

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
- Idempotent: each alert's `external_id` is stored once. Sending the same alert again still returns 201, with `"stored": 0`. The response is `{"received": n, "stored": m}`.
- Dedup: each new `firing` alert joins the open incident with the same `fingerprint` (or creates one) and adds an `alert_received` event to its timeline. At most one open incident per fingerprint (partial unique index).
- Auto-resolve: each new `resolved` alert resolves the open incident with the same `fingerprint`, sets `resolved_at` and adds an `alert_resolved` event. If no incident is open, the alert is only stored.

Status rules: `open → acknowledged → resolved`, or `open → resolved`. Any other change returns **409 Conflict**. Each change sets `acknowledged_at` or `resolved_at`.

Each status change also writes a timeline event, in the same transaction as the change.

## Design decisions
- **Idempotency (same message → stored once):** monitoring tools retry, so the same alert can arrive twice. `alerts.external_id` is unique and the insert uses `ON CONFLICT DO NOTHING`, so a repeat is skipped and still returns 201.
- **Dedup (many alerts, one problem → one incident):** alerts with the same `fingerprint` join the open incident instead of creating new ones. A partial unique index (`WHERE status <> 'resolved'`) allows one open incident per fingerprint, so a problem that comes back later opens a new incident.
- **The database is the final safety net:** both rules are database constraints, not just Python checks. Two copies of an alert sent at the same moment still give one stored alert and one incident (tested with 2 threads).

## Roadmap
- [x] **v0.1** Incident core: create, list and update incidents with a status state machine
- [x] **v0.2** Alert ingestion: idempotent alerts, deduplicated into incidents
- [ ] **v0.3** Background processing: Postgres-based queue, retries, dead letters, outbox notifications
- [ ] **v1.0** Metrics and AI summaries of resolved incidents
