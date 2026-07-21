from __future__ import annotations

import logging

from service.common.llm_client import LLMClient
from service.handlers.base import DisclosureHandler
from service.handlers.circumstance import CircumstanceHandler
from service.handlers.payment import PaymentHandler
from service.notifications.queue import NotificationQueue

logger = logging.getLogger(__name__)

PAYMENT = "payment"
CIRCUMSTANCE = "circumstance"


def resolve_event_type(event_type: str) -> str:
    """Нормализует произвольный event_type фида в логический ключ обработчика.

    Примечание: реальные значения event_type из ленты нужно подтвердить и
    заменить сопоставление по подстроке на точные коды типов раскрытий.
    """
    text = (event_type or "").strip()
    if (
        text
        == "Сообщение представителя владельцев облигаций о выявлении обстоятельств, которые могут повлечь нарушение прав и законных интересов владельцев облигаций"
    ):
        return CIRCUMSTANCE
    if (
        text
        == "Выплаченные доходы или иные выплаты, причитающиеся владельцам ценных бумаг эмитента"
    ):
        return PAYMENT
    return PAYMENT  # fallback по умолчанию


class HandlerRegistry:
    """Реестр обработчиков по типу раскрытия."""

    def __init__(self, llm: LLMClient, queue: NotificationQueue) -> None:
        """Собирает инстансы обработчиков с общими зависимостями."""
        self._handlers: dict[str, DisclosureHandler] = {
            PAYMENT: PaymentHandler(llm),
            CIRCUMSTANCE: CircumstanceHandler(llm, queue),
        }

    def get(self, event_type: str) -> DisclosureHandler:
        """Возвращает обработчик для event_type."""
        key = resolve_event_type(event_type)
        return self._handlers[key]

    def get_by_key(self, key: str) -> DisclosureHandler:
        """Возвращает обработчик по логическому ключу (PAYMENT/CIRCUMSTANCE)."""
        return self._handlers[key]
