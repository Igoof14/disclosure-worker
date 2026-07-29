from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from google.api_core.exceptions import AlreadyExists
from google.cloud import tasks_v2
from google.protobuf import timestamp_pb2

from service.config import settings
from service.notifications.scope import AlertScope

logger = logging.getLogger(__name__)


@dataclass
class UserNotificationTask:
    """Задача рассылки одному подписчику.

    ``payload`` — готовый конверт события для бота
    (``{telegram_id, scope, alerts: [...]}``).
    """

    telegram_id: int
    scope: AlertScope
    alert_key: str
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def task_id(self) -> str:
        """Детерминированное имя задачи = дедуп на стороне очереди.

        Ключ алерта хэшируем: это message_id раскрытия, в имени задачи он может
        не пройти по допустимым символам и длине.
        """
        digest = hashlib.sha256(self.alert_key.encode()).hexdigest()[:16]
        return f"disclosure-{self.scope.value}-{self.telegram_id}-{digest}"


class NotificationQueue(Protocol):
    """Абстракция очереди рассылки алертов."""

    async def submit(self, task: UserNotificationTask) -> None:
        """Ставит задачу рассылки в очередь."""
        ...


class OutboxOnlyQueue:
    """Стаб: строка остаётся в outbox (status=pending), enqueue не выполняется.

    Используется, пока не задан gcp_tasks_queue и notify_worker_url.
    """

    async def submit(self, task: UserNotificationTask) -> None:
        """Логирует намерение поставить задачу (реальный enqueue отключён)."""
        logger.info(
            "OutboxOnlyQueue: алерт %s пользователю %s (%s) не отправлен — очередь не настроена",
            task.alert_key,
            task.telegram_id,
            task.scope.value,
        )


class CloudTasksQueue:
    """Постановка задачи рассылки в Google Cloud Tasks (HTTP target + OIDC)."""

    def __init__(
        self,
        *,
        project: str,
        queue: str,
        location: str,
        worker_url: str,
        service_account: str | None,
        token_audience: str | None,
        bulk_delay_seconds: int,
    ) -> None:
        """Сохраняет параметры очереди; клиент создаётся лениво."""
        self._project = project
        self._queue = queue
        self._location = location
        self._worker_url = worker_url
        self._service_account = service_account
        self._token_audience = token_audience or worker_url
        self._bulk_delay_seconds = bulk_delay_seconds
        self._client: tasks_v2.CloudTasksClient | None = None

    def _queue_path(self, client: tasks_v2.CloudTasksClient) -> str:
        return client.queue_path(self._project, self._location, self._queue)

    def _build_task(self, client: tasks_v2.CloudTasksClient, task: UserNotificationTask) -> dict:
        parent = self._queue_path(client)
        http_request: dict = {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": self._worker_url,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(task.payload, ensure_ascii=False).encode("utf-8"),
        }
        # Cloud Tasks требует https для запросов с OIDC-токеном. Для http-цели
        # токен не прикрепляем — эндпоинт остаётся без аутентификации.
        if self._service_account and self._worker_url.startswith("https://"):
            http_request["oidc_token"] = {
                "service_account_email": self._service_account,
                # Бот сверяет aud со своим API_AUDIENCE — это базовый URL сервиса,
                # а не путь эндпоинта.
                "audience": self._token_audience,
            }
        elif not self._worker_url.startswith("https://"):
            logger.warning(
                "notify_worker_url не https — задача ставится без OIDC, эндпоинт "
                "приёмника не аутентифицирован (закрой firewall'ом)"
            )

        payload: dict[str, Any] = {
            "name": f"{parent}/tasks/{task.task_id}",
            "http_request": http_request,
        }

        # Рыночная аудитория ждёт: держатели бумаг получают алерт первыми.
        if task.scope is AlertScope.MARKET and self._bulk_delay_seconds:
            schedule_time = timestamp_pb2.Timestamp()
            schedule_time.FromDatetime(
                datetime.now(UTC) + timedelta(seconds=self._bulk_delay_seconds)
            )
            payload["schedule_time"] = schedule_time

        return payload

    def _create_task_sync(self, task: UserNotificationTask) -> None:
        client = self._client
        if client is None:
            client = tasks_v2.CloudTasksClient()
            self._client = client
        request = {"parent": self._queue_path(client), "task": self._build_task(client, task)}
        try:
            client.create_task(request=request)
        except AlreadyExists:
            # Идемпотентность: задача этому пользователю по этому алерту уже стоит.
            logger.info(
                "CloudTasks: задача %s пользователю %s уже существует",
                task.alert_key,
                task.telegram_id,
            )

    async def submit(self, task: UserNotificationTask) -> None:
        """Создаёт HTTP-задачу в Cloud Tasks (не блокирует event loop)."""
        await asyncio.to_thread(self._create_task_sync, task)
        logger.info(
            "CloudTasks: поставлена задача %s пользователю %s (%s)",
            task.alert_key,
            task.telegram_id,
            task.scope.value,
        )


def build_queue() -> NotificationQueue:
    """Собирает очередь по конфигу.

    Реальный CloudTasksQueue включается только когда заданы и очередь, и URL
    приёмника — иначе слать некуда, работает стаб (без 500 на проде).
    """
    if settings.gcp_tasks_queue and settings.notify_worker_url:
        return CloudTasksQueue(
            project=settings.llm_project,
            queue=settings.gcp_tasks_queue,
            location=settings.gcp_tasks_location or settings.llm_location,
            worker_url=settings.notify_worker_url,
            service_account=settings.notify_service_account,
            token_audience=settings.notify_token_audience,
            bulk_delay_seconds=settings.bulk_delay_seconds,
        )
    logger.warning(
        "Cloud Tasks не сконфигурирован (queue=%s, worker_url=%s) — используется стаб OutboxOnlyQueue",
        settings.gcp_tasks_queue,
        settings.notify_worker_url,
    )
    return OutboxOnlyQueue()
