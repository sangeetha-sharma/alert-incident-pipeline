from fastapi import FastAPI

app = FastAPI(title="Fake webhook receiver")


@app.post("/webhook")
def receive(body: dict) -> dict[str, str]:
    print(f"Notification received: {body}")
    return {"status": "ok"}
