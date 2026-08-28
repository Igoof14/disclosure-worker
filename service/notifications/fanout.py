"""Разворот алерта на получателей и постановка задач в очередь.

Канон экосистемы: продюсер сам резолвит адресатов и ставит по одной задаче на
`telegram_id`, а бот только форматирует текст и шлёт в Telegram. Так же устроены
fns-monitoring, price-monitoring и rating-monitoring.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy.ext.asyncio import async_sessionmaker

from service.backend_client import BackendClient
from service.common.schemas import RiskLevel
from service.config import settings
from service.database import session_scope
from service.handlers.base import PendingAlert
from service.notifications.queue import NotificationQueue, UserNotificationTask
from service.notifications.recipients import MatchedBond, Recipient, RecipientRepository
from service.notifications.scope import AlertScope
from service.risk import rules

logger = logging.getLogger(__name__)


class AlertDispatcher:
    """Резолвит получателей алерта и ставит им задачи рассылки."""

    def __init__(
        self,
        session_factory: async_sessionmaker,
        queue: NotificationQueue,
    ) -> None:
        """Читает подписчиков своей сессией: разбор к этому моменту уже закоммичен."""
        self._session_factory = session_factory
        self._queue = queue

    async def dispatch(self, alert: PendingAlert) -> int:
        """Рассылает алерт обеим аудиториям.

        Returns:
            Сколько задач реально поставлено в очередь.

        """
        tasks = await self._build_tasks(alert)
        if not tasks:
            logger.info("Алерт %s никого не затронул", alert.alert_key)
            return 0

        semaphore = asyncio.Semaphore(settings.fanout_concurrency)

        async def submit(task: UserNotificationTask) -> None:
            async with semaphore:
                await self._queue.submit(task)

        results = await asyncio.gather(
            *(submit(task) for task in tasks), return_exceptions=True
        )

        # Ошибка по одному получателю не должна отменять рассылку остальным:
        # повторная постановка безопасна (детерминированное имя задачи).
        failed = 0
        for task, result in zip(tasks, results, strict=True):
            if isinstance(result, BaseException):
                failed += 1
                logger.error(
                    "Не удалось поставить задачу пользователю %s по алерту %s: %s",
                    task.telegram_id,
                    task.alert_key,
                    result,
                )

        enqueued = len(tasks) - failed
        logger.info(
            "Алерт %s разослан: %d задач(и) из %d", alert.alert_key, enqueued, len(tasks)
        )
        return enqueued

    async def _build_tasks(self, alert: PendingAlert) -> list[UserNotificationTask]:
        """Собирает задачи по обеим аудиториям с учётом персональных порогов."""
        # Подписки, пороги и признак токена — из backend'а: `disclosure_alert_settings`,
        # `bot_users` и `broker_tokens` принадлежат ему. Обе аудитории приезжают одним
        # ответом, поэтому пересечься и продублировать алерт они не могут.
        async with BackendClient(
            settings.backend_base_url,
            settings.backend_audience,
            timeout=settings.backend_timeout_seconds,
        ) as api:
            subscribers = await api.disclosure_audience()

        market = [
            Recipient(row.telegram_id, row.min_risk_level)
            for row in subscribers
            if not row.has_token
        ]

        async with session_scope(self._session_factory) as session:
            repo = RecipientRepository(session)
            holders = await repo.list_holders(
                issuer_inn=alert.issuer_inn,
                isins=alert.isins,
                subscribers=[row for row in subscribers if row.has_token],
            )
            market_bonds = (
                await repo.list_emitter_bonds(
                    issuer_inn=alert.issuer_inn,
                    isins=alert.isins,
                    limit=settings.market_bonds_per_emitter,
                )
                if market
                else []
            )

        tasks = [
            self._task(alert, recipient, AlertScope.PORTFOLIO, recipient.bonds)
            for recipient in holders
            if self._wants(alert, recipient)
        ]
        tasks += [
            self._task(alert, recipient, AlertScope.MARKET, market_bonds)
            for recipient in market
            if self._wants(alert, recipient)
        ]
        return tasks

    def _wants(self, alert: PendingAlert, recipient: Recipient) -> bool:
        """Проходит ли алерт персональный порог тяжести подписчика."""
        return rules.meets_threshold(alert.risk_level, _min_level(recipient))

    def _task(
        self,
        alert: PendingAlert,
        recipient: Recipient,
        scope: AlertScope,
        bonds: list[MatchedBond],
    ) -> UserNotificationTask:
        """Конверт события для одного получателя."""
        item = dict(alert.payload)
        item["matched_bonds"] = [bond.as_payload() for bond in bonds]
        return UserNotificationTask(
            telegram_id=recipient.telegram_id,
            scope=scope,
            alert_key=alert.alert_key,
            payload={
                "telegram_id": recipient.telegram_id,
                "scope": scope.value,
                "alerts": [item],
            },
        )


def _min_level(recipient: Recipient) -> RiskLevel:
    """Персональный порог подписчика.

    Значение хранит чужой сервис свободной строкой, поэтому нераспознанное не
    роняет рассылку — откатываемся на общесервисный порог.
    """
    try:
        return RiskLevel(recipient.min_risk_level)
    except ValueError:
        logger.warning(
            "Неизвестный min_risk_level=%r у %s — берём общесервисный порог",
            recipient.min_risk_level,
            recipient.telegram_id,
        )
        return RiskLevel(settings.alert_threshold)
