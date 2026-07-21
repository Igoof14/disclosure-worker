from __future__ import annotations

from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.schemas import DisclosureEventItem
from service.models import NotificationOutbox


class DisclosureHandler(Protocol):
    """Обработчик одного типа раскрытия.

    Выполняет разбор и запись в рамках переданной транзакции. Возвращает строки
    outbox, которые нужно поставить в очередь ПОСЛЕ коммита (может быть пусто).
    """

    async def handle(
        self, event: DisclosureEventItem, session: AsyncSession
    ) -> list[NotificationOutbox]:
        """Разбирает событие и возвращает строки outbox для постановки в очередь."""
        ...
