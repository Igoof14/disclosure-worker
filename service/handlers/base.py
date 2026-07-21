from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.schemas import DisclosureEventItem


@dataclass
class NotificationTask:
    """Задача на рассылку, готовая к постановке в очередь после коммита."""

    alert_key: str
    outbox_id: int
    payload: dict[str, Any] = field(default_factory=dict)


class DisclosureHandler(Protocol):
    """Обработчик одного типа раскрытия.

    Выполняет разбор и запись в рамках переданной транзакции. Возвращает задачи
    на рассылку, которые нужно поставить в очередь ПОСЛЕ коммита (может быть пусто).
    """

    async def handle(
        self, event: DisclosureEventItem, session: AsyncSession
    ) -> list[NotificationTask]:
        """Разбирает событие и возвращает задачи на рассылку."""
        ...
