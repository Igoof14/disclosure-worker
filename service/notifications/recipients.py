"""Кому адресовать алерт о раскрытии.

Таблицы здесь чужие: `user_bonds` ведёт `users_bonds`, `moex_bonds`/`moex_emitters` —
импортёры MOEX. Поэтому только сырой SQL, без ORM-моделей — как в
`fns-monitoring/fns_monitoring/repository.py`.

Подписки и признак токена сюда не приходят: `disclosure_alert_settings`, `bot_users`
и `broker_tokens` принадлежат `bondelo-backend` и читаются через его API — см.
`service/backend_client.py`. Здесь остаётся только матчинг по портфелю.

Две непересекающиеся аудитории: держатели бумаг эмитента (есть токен → есть
строки в `user_bonds`) и подписчики без токена, которым идут все эмитенты подряд.
Непересечение обеспечивает backend одним признаком `has_token`, а не два запроса
с независимыми условиями, как было раньше.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from service.backend_client import DisclosureSubscriber

logger = logging.getLogger(__name__)


@dataclass
class MatchedBond:
    """Выпуск, который показываем пользователю в сообщении."""

    isin: str
    name: str

    def as_payload(self) -> dict[str, str]:
        """Представление для payload задачи."""
        return {"isin": self.isin, "name": self.name}


@dataclass
class Recipient:
    """Подписчик и его персональный порог тяжести."""

    telegram_id: int
    min_risk_level: str
    bonds: list[MatchedBond] = field(default_factory=list)


# Держатели: матчим и по ISIN из раскрытия, и по ИНН эмитента. ISIN-ы извлекает
# LLM, и они покрывают не все выпуски эмитента — совпадение по ИНН добирает
# остальные (так же делает rating-monitoring).
#
# :bot_user_ids — подписчики с токеном, из API backend'а. Это `bot_users.id`, на
# который ссылается `user_bonds`; собственной проверки токена здесь больше нет.
_HOLDERS_QUERY = text("""
    SELECT DISTINCT
        ub.bot_user_id,
        b.isin,
        COALESCE(b.shortname, b.name, b.secid) AS bond_name
    FROM user_bonds ub
    JOIN moex_bonds b ON b.isin = ub.isin OR b.secid = ub.ticker
    LEFT JOIN moex_emitters e ON e.emitter_id = b.emitter_id
    WHERE ub.bot_user_id = ANY(:bot_user_ids)
      -- Отдельная проверка на NULL не нужна: сравнение с NULL даёт NULL,
      -- то есть строка не проходит. Явное `:inn IS NOT NULL` ломает вывод
      -- типа параметра в asyncpg (AmbiguousParameterError).
      AND (b.isin = ANY(:isins) OR e.inn = :inn)
    ORDER BY ub.bot_user_id, bond_name
""")


_EMITTER_BONDS_QUERY = text("""
    SELECT DISTINCT
        b.isin,
        COALESCE(b.shortname, b.name, b.secid) AS bond_name
    FROM moex_bonds b
    LEFT JOIN moex_emitters e ON e.emitter_id = b.emitter_id
    WHERE b.matdate >= current_date
      AND (b.isin = ANY(:isins) OR e.inn = :inn)
    ORDER BY bond_name
""")


class RecipientRepository:
    """Резолв получателей алерта по ИНН эмитента и ISIN-ам выпусков."""

    def __init__(self, session: AsyncSession) -> None:
        """Работает в переданной сессии (после коммита разбора)."""
        self._session = session

    async def list_holders(
        self, *, issuer_inn: str | None, isins: list[str], subscribers: Sequence[DisclosureSubscriber]
    ) -> list[Recipient]:
        """Подписчики, у которых в портфеле есть бумаги этого эмитента.

        Args:
            issuer_inn: ИНН эмитента раскрытия.
            isins: ISIN-ы, извлечённые из раскрытия.
            subscribers: Подписчики с подключённым токеном, из API backend'а —
                они же задают круг пользователей в запросе и приносят свой порог.

        """
        if not subscribers:
            return []

        by_bot_user_id = {row.bot_user_id: row for row in subscribers}
        result = await self._session.execute(
            _HOLDERS_QUERY,
            {"inn": issuer_inn, "isins": isins, "bot_user_ids": list(by_bot_user_id)},
        )

        holders: dict[int, Recipient] = {}
        for bot_user_id, isin, bond_name in result:
            subscriber = by_bot_user_id[bot_user_id]
            recipient = holders.setdefault(
                subscriber.telegram_id,
                Recipient(subscriber.telegram_id, subscriber.min_risk_level),
            )
            recipient.bonds.append(MatchedBond(isin=isin, name=bond_name))

        logger.info("Держателей бумаг эмитента: %d", len(holders))
        return list(holders.values())

    async def list_emitter_bonds(
        self, *, issuer_inn: str | None, isins: list[str], limit: int
    ) -> list[MatchedBond]:
        """Непогашенные выпуски эмитента для рыночного сообщения."""
        result = await self._session.execute(
            _EMITTER_BONDS_QUERY, {"inn": issuer_inn, "isins": isins}
        )
        return [MatchedBond(isin=isin, name=name) for isin, name in result][:limit]
