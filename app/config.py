from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/incidents"
    )
    api_key: str = "dev-api-key"
    webhook_url: str = "http://localhost:9000/webhook"


settings = Settings()
