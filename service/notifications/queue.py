from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Protocol

from google.api_core.exceptions import AlreadyExists
from google.cloud import tasks_v2

from service.config import settings
from service.handlers.base import NotificationTask

logger = logging.getLogger(__name__)


class NotificationQueue(Protocol):
    """Абстракция очереди рассылки алертов."""

    async def submit(self, task: NotificationTask) -> None:
        """Ставит задачу рассылки в очередь."""
        ...


class OutboxOnlyQueue:
    """Стаб: строка остаётся в outbox (status=pending), enqueue не выполняется.

    Используется, пока не задан gcp_tasks_queue и notify_worker_url.
    """

    async def submit(self, task: NotificationTask) -> None:
        """Логирует намерение поставить задачу (реальный enqueue отключён)."""
        logger.info(
            "OutboxOnlyQueue: алерт %s (outbox_id=%s) не отправлен — очередь не настроена",
            task.alert_key,
            task.outbox_id,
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
    ) -> None:
        """Сохраняет параметры очереди; клиент создаётся лениво."""
        self._project = project
        self._queue = queue
        self._location = location
        self._worker_url = worker_url
        self._service_account = service_account
        self._client: tasks_v2.CloudTasksClient | None = None

    def _queue_path(self, client: tasks_v2.CloudTasksClient) -> str:
        return client.queue_path(self._project, self._location, self._queue)

    def _build_task(self, client: tasks_v2.CloudTasksClient, task: NotificationTask) -> dict:
        # Детерминированное имя = дедуп на стороне очереди (тот же alert_key не
        # создаст вторую задачу).
        task_id = hashlib.sha256(task.alert_key.encode()).hexdigest()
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
                "audience": self._worker_url,
            }
        elif not self._worker_url.startswith("https://"):
            logger.warning(
                "notify_worker_url не https — задача ставится без OIDC, эндпоинт "
                "приёмника не аутентифицирован (закрой firewall'ом)"
            )
        return {
            "name": f"{parent}/tasks/{task_id}",
            "http_request": http_request,
        }

    def _create_task_sync(self, task: NotificationTask) -> None:
        client = self._client
        if client is None:
            client = tasks_v2.CloudTasksClient()
            self._client = client
        request = {"parent": self._queue_path(client), "task": self._build_task(client, task)}
        try:
            client.create_task(request=request)
        except AlreadyExists:
            # Идемпотентность: задача с таким alert_key уже поставлена.
            logger.info("CloudTasks: задача для %s уже существует", task.alert_key)

    async def submit(self, task: NotificationTask) -> None:
        """Создаёт HTTP-задачу в Cloud Tasks (не блокирует event loop)."""
        await asyncio.to_thread(self._create_task_sync, task)
        logger.info("CloudTasks: поставлена задача %s (outbox_id=%s)", task.alert_key, task.outbox_id)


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
        )
    logger.warning(
        "Cloud Tasks не сконфигурирован (queue=%s, worker_url=%s) — используется стаб OutboxOnlyQueue",
        settings.gcp_tasks_queue,
        settings.notify_worker_url,
    )
    return OutboxOnlyQueue()
