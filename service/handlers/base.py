from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.schemas import DisclosureEventItem, RiskLevel


@dataclass
class PendingAlert:
    """Алерт, готовый к развороту на получателей после коммита.

    Это ещё не задача очереди: адресатов знает только fan-out
    (``notifications/fanout.py``), он же превращает алерт в задачу на каждого
    подписчика. ``issuer_inn``/``isins``/``risk_level`` нужны именно для этого —
    матчинг портфелей и персональный порог тяжести.
    """

    alert_key: str
    outbox_id: int
    risk_level: RiskLevel
    issuer_inn: str | None = None
    isins: list[str] = field(default_factory=list)
    payload: dict[str, Any] = field(default_factory=dict)


class DisclosureHandler(Protocol):
    """Обработчик одного типа раскрытия.

    Выполняет разбор и запись в рамках переданной транзакции. Возвращает алерты,
    которые нужно разослать ПОСЛЕ коммита (может быть пусто).
    """

    async def handle(
        self, event: DisclosureEventItem, session: AsyncSession
    ) -> list[PendingAlert]:
        """Разбирает событие и возвращает алерты к рассылке."""
        ...
