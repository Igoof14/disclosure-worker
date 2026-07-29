from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфиг сервиса."""

    database_url: str

    # --- LLM ---
    llm_project: str = "bond-invest"
    llm_location: str = "global"  # global-эндпоинт: больший пул DSQ, меньше 429
    llm_model: str = "gemini-2.5-flash"

    # --- Уведомления ---
    alert_threshold: str = "low"  # минимальный RiskLevel для постановки алерта

    # --- Google Cloud Tasks (None → стаб OutboxOnlyQueue) ---
    gcp_tasks_queue: str | None = "bot-alerts"
    gcp_tasks_location: str | None = "europe-west3"
    notify_worker_url: str | None = (
        "https://bot-772435034855.europe-west3.run.app/events/disclosure"
    )
    notify_service_account: str | None = "cloud-tasks-invoker@bond-invest.iam.gserviceaccount.com"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


settings = Settings()  # type: ignore
