"""Клиент внутреннего API bondelo-backend.

ВНИМАНИЕ: файл вендорится без изменений в пять сервисов — disclosure-parsing-worker,
rating-monitoring, fns-monitoring, bondelo-reminders, price-monitoring. Правка идёт
сразу во все пять копий.

Зачем он есть. Таблицы `bot_users`, `broker_tokens` и пять `*_alert_settings`
принадлежат backend'у, но раньше каждый сервис читал их своим сырым SQL. Когда токен
переехал из колонки `bot_users.tinvest_token` в таблицу `broker_tokens`, все пять
сломались одновременно и молча — падением на `UndefinedColumnError` в проде. Теперь
аудиторию алерта считает backend, а сервис спрашивает её здесь.

Аутентификация — OIDC ID-token Cloud Run: на проде он берётся из metadata-сервера
service account'а, под которым запущен сервис. Секретов хранить не нужно.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import time as clock_time
from typing import Any, Literal, Self

import httpx
from google.auth import jwt
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

logger = logging.getLogger(__name__)

# Какую половину подписчиков запрашивать. Держатель токена получает алерт, сматченный
# по его портфелю; у пользователя без токена портфеля нет, и ему адресуется весь рынок.
# Половины не пересекаются — на этом держится то, что одно событие не придёт дважды.
Audience = Literal["all", "portfolio", "market"]


class BackendUnavailableError(RuntimeError):
    """Backend не ответил за отведённые попытки.

    Наружу, а не пустой список: джоб, «успешно» завершившийся без единого алерта,
    в логах неотличим от джоба, которому некому было слать.
    """


@dataclass(frozen=True, slots=True)
class Subscriber:
    """Подписчик секции уведомлений.

    ``bot_user_id`` — это ``bot_users.id``, на который ссылается ``user_bonds``.
    С ним портфельный запрос обходится без join'а к чужой таблице.
    """

    telegram_id: int
    bot_user_id: int
    has_token: bool


@dataclass(frozen=True, slots=True)
class OfferSubscriber(Subscriber):
    """Подписчик напоминаний об офертах: за сколько дней и в какое время."""

    first_alert: int
    second_alert: int
    # Без таймзоны: и бот, и bondelo-reminders читают это как московское время.
    notification_time: clock_time


@dataclass(frozen=True, slots=True)
class PriceSubscriber(Subscriber):
    """Подписчик ценовых алертов с его порогами, в процентах."""

    drop_warning_threshold: float
    drop_critical_threshold: float
    rise_warning_threshold: float
    rise_critical_threshold: float


@dataclass(frozen=True, slots=True)
class FnsSubscriber(Subscriber):
    """Подписчик алертов о блокировках счетов ФНС; своих полей у секции нет."""


@dataclass(frozen=True, slots=True)
class DisclosureSubscriber(Subscriber):
    """Подписчик алертов о раскрытиях с персональным порогом тяжести."""

    min_risk_level: str


@dataclass(frozen=True, slots=True)
class RatingSubscriber(Subscriber):
    """Подписчик рейтинговых алертов и агентства, на которые он подписан.

    Коды произвольны: их множество принадлежит скраперам, и сервис сверяет их
    со своим enum сам.
    """

    agencies: tuple[str, ...]


def _base(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "telegram_id": row["telegram_id"],
        "bot_user_id": row["bot_user_id"],
        "has_token": row["has_token"],
    }


class BackendClient:
    """Асинхронный клиент `/api/v1/internal`.

    Используется как контекстный менеджер:

        async with BackendClient(settings.backend_base_url, settings.backend_audience) as api:
            subscribers = await api.fns_audience()
    """

    def __init__(
        self,
        base_url: str,
        audience: str,
        *,
        timeout: float = 10.0,
        attempts: int = 3,
    ) -> None:
        """Запоминает адрес backend'а и политику повторов; сессия открывается в __aenter__."""
        self._base_url = base_url.rstrip("/")
        # Пустая аудитория — локальный запуск против backend'а без авторизации
        # (он сам пропускает проверку при APP_ENV=local).
        self._audience = audience
        self._timeout = timeout
        self._attempts = attempts
        self._client: httpx.AsyncClient | None = None
        self._token: str | None = None
        self._token_expiry = 0.0

    async def __aenter__(self) -> Self:
        """Открывает HTTP-сессию на время работы с API."""
        self._client = httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout)
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        """Закрывает HTTP-сессию."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _headers(self) -> dict[str, str]:
        if not self._audience:
            return {}
        if self._token is None or time.time() >= self._token_expiry:
            # Синхронный вызов ходит в metadata-сервер — уводим его с event loop.
            token = await asyncio.to_thread(
                google_id_token.fetch_id_token, google_requests.Request(), self._audience
            )
            claims = jwt.decode(token, verify=False)
            self._token = token
            # Минута запаса: токен не должен истечь между проверкой и ответом backend'а.
            self._token_expiry = float(claims.get("exp", time.time() + 600)) - 60
        return {"Authorization": f"Bearer {self._token}"}

    async def _get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        if self._client is None:
            raise RuntimeError("BackendClient используется вне 'async with'")

        last_error: Exception | None = None
        for attempt in range(1, self._attempts + 1):
            try:
                headers = await self._headers()
                response = await self._client.get(path, params=params, headers=headers)
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as error:
                last_error = error
                logger.warning(
                    "backend %s: попытка %d/%d не удалась: %s",
                    path,
                    attempt,
                    self._attempts,
                    error,
                )
                if attempt < self._attempts:
                    await asyncio.sleep(2 ** (attempt - 1))

        raise BackendUnavailableError(
            f"backend не ответил на {path} за {self._attempts} попытки"
        ) from last_error

    async def _audience_rows(self, section: str, audience: Audience) -> list[dict[str, Any]]:
        body = await self._get(f"/api/v1/internal/audiences/{section}", {"audience": audience})
        rows: list[dict[str, Any]] = body["subscribers"]
        logger.info("backend: аудитория %s/%s — %d подписчиков", section, audience, len(rows))
        return rows

    async def offers_audience(self, audience: Audience = "all") -> list[OfferSubscriber]:
        """Подписчики напоминаний об офертах, с их порогами и временем доставки."""
        return [
            OfferSubscriber(
                **_base(row),
                first_alert=row["first_alert"],
                second_alert=row["second_alert"],
                notification_time=clock_time.fromisoformat(row["notification_time"]),
            )
            for row in await self._audience_rows("offers", audience)
        ]

    async def prices_audience(self, audience: Audience = "all") -> list[PriceSubscriber]:
        """Подписчики ценовых алертов, с четырьмя порогами."""
        return [
            PriceSubscriber(
                **_base(row),
                drop_warning_threshold=row["drop_warning_threshold"],
                drop_critical_threshold=row["drop_critical_threshold"],
                rise_warning_threshold=row["rise_warning_threshold"],
                rise_critical_threshold=row["rise_critical_threshold"],
            )
            for row in await self._audience_rows("prices", audience)
        ]

    async def fns_audience(self, audience: Audience = "all") -> list[FnsSubscriber]:
        """Подписчики алертов о блокировках счетов ФНС."""
        return [FnsSubscriber(**_base(row)) for row in await self._audience_rows("fns", audience)]

    async def disclosure_audience(self, audience: Audience = "all") -> list[DisclosureSubscriber]:
        """Подписчики алертов о раскрытиях, с персональным порогом тяжести."""
        return [
            DisclosureSubscriber(**_base(row), min_risk_level=row["min_risk_level"])
            for row in await self._audience_rows("disclosure", audience)
        ]

    async def ratings_audience(self, audience: Audience = "all") -> list[RatingSubscriber]:
        """Подписчики рейтинговых алертов — одна строка на пользователя.

        Коды агентств произвольны: их множество принадлежит скраперам, и сервис
        сверяет их со своим enum сам.
        """
        return [
            RatingSubscriber(**_base(row), agencies=tuple(row["agencies"]))
            for row in await self._audience_rows("ratings", audience)
        ]
