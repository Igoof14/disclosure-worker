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
    gcp_tasks_queue: str | None = None
    gcp_tasks_location: str | None = None
    notify_worker_url: str | None = None
    notify_service_account: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


settings = Settings()  # type: ignore
