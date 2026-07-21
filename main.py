import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from service.common.llm_client import LLMClient
from service.common.schemas import DisclosureEventItem
from service.config import settings
from service.database import create_engine, create_session_factory, create_tables, session_scope
from service.handlers.registry import HandlerRegistry
from service.notifications.queue import build_queue
from service.repository import NotificationOutboxRepository

logger = logging.getLogger(__name__)

engine = create_engine(settings.database_url)
session_factory = create_session_factory(engine)

llm = LLMClient()
queue = build_queue()
registry = HandlerRegistry(llm)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Создаёт таблицы на старте (миграции — отдельный шаг, см. план)."""
    await create_tables(engine)
    yield


app = FastAPI(lifespan=lifespan)


async def _run(handler, payload: DisclosureEventItem) -> dict[str, bool]:
    """Разбор в транзакции; постановка алертов в очередь после коммита."""
    async with session_scope(session_factory) as session:
        tasks = await handler.handle(payload, session)

    for task in tasks:
        await queue.submit(task)
        async with session_scope(session_factory) as session:
            await NotificationOutboxRepository(session).mark_enqueued(task.outbox_id)

    return {"ok": True}


@app.post("/parse")
async def parse(payload: DisclosureEventItem) -> dict[str, bool]:
    """Единая точка входа: маршрутизирует раскрытие по event_type."""
    logger.info(
        "Request received: company=%s event_type=%s", payload.company, payload.event_type
    )
    return await _run(registry.get(payload.event_type), payload)
