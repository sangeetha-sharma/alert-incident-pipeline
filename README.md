# Alert → Incident Pipeline

![CI](https://github.com/sangeetha-sharma/alert-incident-pipeline/actions/workflows/ci.yml/badge.svg)

A backend service that receives alerts from monitoring tools, removes duplicates, groups them into incidents, processes them in the background with retries, sends notifications, writes AI summaries of resolved incidents, and exposes metrics.

**Status:** in progress

## Stack
Python, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Docker Compose, pytest, GitHub Actions, Prometheus.

## Run locally
```bash
uv sync
uv run fastapi dev app/main.py
```
Then open http://localhost:8000/docs

## Run tests
```bash
uv run pytest
```

## Roadmap
- [ ] **v0.1** Incident core: create, list and update incidents with a status state machine
- [ ] **v0.2** Alert ingestion: idempotent alerts, deduplicated into incidents
- [ ] **v0.3** Background processing: Postgres-based queue, retries, dead letters, outbox notifications
- [ ] **v1.0** Metrics and AI summaries of resolved incidents

What's in it:
- ![CI](...badge.svg) is the CI badge: an image GitHub draws as green or red. It will show "no status" until Piece 6 adds the CI file.
- uv sync is the command for anyone who clones your repo. It reads uv.lock and installs the exact same versions you have.
- The roadmap uses - [ ] checkboxes that you'll tick on each release day.
