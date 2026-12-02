from fastapi import FastAPI, Response, status

from app.db import check_database

app = FastAPI(title="Alert Incident Pipeline")


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    if check_database():
        return {"status": "ok", "database": "ok"}

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "error", "database": "unavailable"}
