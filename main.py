import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from service.common.llm_client import LLMClient
from service.common.schemas import DisclosureEventItem
from service.config import settings
from service.database import create_engine, create_session_factory, create_tables, session_scope
from service.handlers.registry import HandlerRegistry
from service.notifications.fanout import AlertDispatcher
from service.notifications.queue import build_queue
from service.repository import NotificationOutboxRepository

logger = logging.getLogger(__name__)

engine = create_engine(settings.database_url)
session_factory = create_session_factory(engine)

llm = LLMClient()
queue = build_queue()
dispatcher = AlertDispatcher(session_factory, queue)
registry = HandlerRegistry(llm)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Создаёт таблицы на старте (миграции — отдельный шаг, см. план)."""
    await create_tables(engine)
    yield


app = FastAPI(lifespan=lifespan)


async def _run(handler, payload: DisclosureEventItem) -> dict[str, bool]:
    """Разбор в транзакции; разворот алертов на получателей после коммита."""
    async with session_scope(session_factory) as session:
        alerts = await handler.handle(payload, session)

    for alert in alerts:
        # Разбор уже сохранён, и повторный запрос его не продублирует
        # (source_message_id UNIQUE), поэтому сбой рассылки не должен рушить
        # ответ — строка остаётся pending и видна для разбора.
        try:
            await dispatcher.dispatch(alert)
        except Exception:
            logger.exception("Рассылка алерта %s не удалась", alert.alert_key)
            continue

        async with session_scope(session_factory) as session:
            await NotificationOutboxRepository(session).mark_enqueued(alert.outbox_id)

    return {"ok": True}


@app.post("/parse")
async def parse(payload: DisclosureEventItem) -> dict[str, bool]:
    """Единая точка входа: маршрутизирует раскрытие по event_type."""
    logger.info(
        "Request received: company=%s event_type=%s", payload.company, payload.event_type
    )
    return await _run(registry.get(payload.event_type), payload)
