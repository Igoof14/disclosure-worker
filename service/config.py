from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфиг сервиса."""

    database_url: str

    # Внутреннее API bondelo-backend: аудитории алертов. Таблицы `bot_users`,
    # `broker_tokens` и `*_alert_settings` принадлежат backend'у, и сервис читает их
    # только отсюда — см. backend_client.py.
    backend_base_url: str = "https://backend-772435034855.europe-west3.run.app"
    # Аудитория OIDC-токена; совпадает с базовым URL. Пустая строка — запрос без
    # авторизации, для локального backend'а с APP_ENV=local.
    backend_audience: str = "https://backend-772435034855.europe-west3.run.app"
    backend_timeout_seconds: float = 10.0

    # --- LLM ---
    llm_project: str = "bond-invest"
    llm_location: str = "global"  # global-эндпоинт: больший пул DSQ, меньше 429
    llm_model: str = "gemini-2.5-flash"

    # --- Уведомления ---
    # Минимальный RiskLevel для постановки алерта. Ниже "low" опускать нельзя:
    # бот принимает только low/medium/high/critical и отбросит такой payload.
    alert_threshold: str = "low"

    # Content-дедуп: гасит повторные раскрытия об одном и том же обстоятельстве
    # (см. risk/dedup.py). Kill switch на случай, если подавление окажется
    # слишком агрессивным на проде.
    dedup_enabled: bool = True

    # Сколько выпусков эмитента показать в рыночном алерте: у получателя нет
    # портфеля, а у крупного эмитента выпусков десятки — сообщение должно
    # оставаться читаемым.
    market_bonds_per_emitter: int = 10
    # Рыночная аудитория ждёт: держатели получают алерт первыми.
    bulk_delay_seconds: int = 60
    # Постановка задач идёт внутри HTTP-запроса /parse, поэтому получателей
    # разворачиваем параллельно — иначе сотня подписчиков это сотня round-trip'ов.
    fanout_concurrency: int = 10

    # --- Google Cloud Tasks (None → стаб OutboxOnlyQueue) ---
    gcp_tasks_queue: str | None = "bot-alerts"
    gcp_tasks_location: str | None = "europe-west3"
    notify_worker_url: str | None = (
        "https://bot-772435034855.europe-west3.run.app/events/disclosure"
    )
    notify_service_account: str | None = "cloud-tasks-invoker@bond-invest.iam.gserviceaccount.com"
    # Аудитория OIDC-токена. Бот сверяет `aud` со своим API_AUDIENCE — это базовый
    # URL сервиса, а не путь эндпоинта, поэтому параметр отдельный от worker_url.
    notify_token_audience: str | None = "https://bot-772435034855.europe-west3.run.app"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


settings = Settings()  # type: ignore
