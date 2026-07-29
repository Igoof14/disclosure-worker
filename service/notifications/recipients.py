"""Кому адресовать алерт о раскрытии.

Таблицы здесь чужие: `disclosure_alert_settings` и `bot_users` ведёт
`bondelo-backend`, `user_bonds` — `users_bonds`, `moex_bonds`/`moex_emitters` —
импортёры MOEX. Поэтому только сырой SQL, без ORM-моделей — как в
`fns-monitoring/fns_monitoring/repository.py`.

Две непересекающиеся аудитории: держатели бумаг эмитента (есть токен → есть
строки в `user_bonds`) и подписчики без токена, которым идут все эмитенты подряд.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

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
_HOLDERS_QUERY = text("""
    SELECT DISTINCT
        s.telegram_id,
        s.min_risk_level,
        b.isin,
        COALESCE(b.shortname, b.name, b.secid) AS bond_name
    FROM disclosure_alert_settings s
    JOIN bot_users u ON u.telegram_id = s.telegram_id
    JOIN user_bonds ub ON ub.bot_user_id = u.id
    JOIN moex_bonds b ON b.isin = ub.isin OR b.secid = ub.ticker
    LEFT JOIN moex_emitters e ON e.emitter_id = b.emitter_id
    WHERE s.alerts_enabled IS TRUE
      AND u.is_active IS TRUE
      -- Токен обязателен, хотя строки в user_bonds уже подразумевают портфель:
      -- при снятии токена бэкенд только обнуляет tinvest_token, а user_bonds
      -- остаются до следующей синхронизации. Без этого условия такой
      -- пользователь попал бы и сюда, и в рыночную аудиторию — два сообщения
      -- об одном раскрытии (имена задач разные, очередь их не схлопнет).
      AND COALESCE(u.tinvest_token, '') <> ''
      -- Отдельная проверка на NULL не нужна: сравнение с NULL даёт NULL,
      -- то есть строка не проходит. Явное `:inn IS NOT NULL` ломает вывод
      -- типа параметра в asyncpg (AmbiguousParameterError).
      AND (b.isin = ANY(:isins) OR e.inn = :inn)
    ORDER BY s.telegram_id, bond_name
""")


_MARKET_SUBSCRIBERS_QUERY = text("""
    SELECT s.telegram_id, s.min_risk_level
    FROM disclosure_alert_settings s
    JOIN bot_users u ON u.telegram_id = s.telegram_id
    WHERE s.alerts_enabled IS TRUE
      AND u.is_active IS TRUE
      -- Пустая строка — легаси-маркер отсутствия токена.
      AND COALESCE(u.tinvest_token, '') = ''
    ORDER BY s.telegram_id
""")


# Выпуски эмитента для рыночного алерта: портфеля у получателя нет, поэтому
# вместо «ваших бумаг» показываем, каких выпусков касается раскрытие.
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

    async def list_holders(self, *, issuer_inn: str | None, isins: list[str]) -> list[Recipient]:
        """Подписчики, у которых в портфеле есть бумаги этого эмитента."""
        result = await self._session.execute(
            _HOLDERS_QUERY, {"inn": issuer_inn, "isins": isins}
        )

        holders: dict[int, Recipient] = {}
        for telegram_id, min_risk_level, isin, bond_name in result:
            recipient = holders.setdefault(
                telegram_id, Recipient(telegram_id, min_risk_level)
            )
            recipient.bonds.append(MatchedBond(isin=isin, name=bond_name))

        logger.info("Держателей бумаг эмитента: %d", len(holders))
        return list(holders.values())

    async def list_market_subscribers(self) -> list[Recipient]:
        """Подписчики без токена — аудитория «весь рынок».

        Аудитории не пересекаются по построению: здесь токена нет, в
        :meth:`list_holders` он обязателен.
        """
        result = await self._session.execute(_MARKET_SUBSCRIBERS_QUERY)
        return [Recipient(telegram_id, min_risk_level) for telegram_id, min_risk_level in result]

    async def list_emitter_bonds(
        self, *, issuer_inn: str | None, isins: list[str], limit: int
    ) -> list[MatchedBond]:
        """Непогашенные выпуски эмитента для рыночного сообщения."""
        result = await self._session.execute(
            _EMITTER_BONDS_QUERY, {"inn": issuer_inn, "isins": isins}
        )
        return [MatchedBond(isin=isin, name=name) for isin, name in result][:limit]
