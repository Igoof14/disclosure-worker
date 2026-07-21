from __future__ import annotations

import logging
from typing import Protocol

from service.config import settings
from service.models import NotificationOutbox

logger = logging.getLogger(__name__)


class NotificationQueue(Protocol):
    """Абстракция очереди рассылки алертов."""

    async def submit(self, outbox_row: NotificationOutbox) -> None:
        """Ставит алерт в очередь рассылки."""
        ...


class OutboxOnlyQueue:
    """Стаб по умолчанию: строка остаётся в outbox (status=pending).

    Реальную постановку в Cloud Tasks подключит CloudTasksQueue, когда появятся
    GCP-данные. Пока просто логируем намерение.
    """

    async def submit(self, outbox_row: NotificationOutbox) -> None:
        """Помечает, что алерт готов к постановке (реальный enqueue — TODO)."""
        logger.info(
            "TODO enqueue: alert_key=%s risk_signal_id=%s (Cloud Tasks не настроен)",
            outbox_row.alert_key,
            outbox_row.risk_signal_id,
        )


class CloudTasksQueue:
    """Постановка задачи рассылки в Google Cloud Tasks (HTTP target).

    Скелет: включается при заданном settings.gcp_tasks_queue. Реализация enqueue —
    TODO до появления реальных данных очереди/URL/service account.
    """

    def __init__(
        self,
        *,
        queue: str,
        location: str | None,
        worker_url: str | None,
        service_account: str | None,
    ) -> None:
        """Сохраняет параметры очереди Cloud Tasks из конфига."""
        self._queue = queue
        self._location = location
        self._worker_url = worker_url
        self._service_account = service_account

    async def submit(self, outbox_row: NotificationOutbox) -> None:
        """Ставит задачу рассылки в Cloud Tasks (пока не реализовано).

        Планируется: задача с детерминированным name=hash(alert_key),
        HTTP target = worker_url, OIDC token из service_account.
        """
        raise NotImplementedError("CloudTasksQueue.submit ещё не реализован")


def build_queue() -> NotificationQueue:
    """Собирает очередь по конфигу: реальная при заданной очереди, иначе стаб."""
    if settings.gcp_tasks_queue:
        return CloudTasksQueue(
            queue=settings.gcp_tasks_queue,
            location=settings.gcp_tasks_location,
            worker_url=settings.notify_worker_url,
            service_account=settings.notify_service_account,
        )
    return OutboxOnlyQueue()
