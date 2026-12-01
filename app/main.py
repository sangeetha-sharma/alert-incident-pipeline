from fastapi import FastAPI

app = FastAPI(title="Alert Incident Pipeline")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
