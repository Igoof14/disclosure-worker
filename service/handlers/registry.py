from __future__ import annotations

import logging

from service.common.llm_client import LLMClient
from service.handlers.base import DisclosureHandler
from service.handlers.circumstance import CircumstanceHandler
from service.handlers.non_fulfillment import NonFulfillmentHandler
from service.handlers.payment import PaymentHandler

logger = logging.getLogger(__name__)

PAYMENT = "payment"
CIRCUMSTANCE = "circumstance"
NON_FULFILLMENT = "non_fulfillment"


def resolve_event_type(event_type: str) -> str:
    """Нормализует произвольный event_type фида в логический ключ обработчика.

    Примечание: реальные значения event_type из ленты нужно подтвердить и
    заменить сопоставление по подстроке на точные коды типов раскрытий.
    """
    text = (event_type or "").strip()
    if (
        text
        == "Сообщение представителя владельцев облигаций о выявлении обстоятельств, которые могут повлечь нарушение прав и законных интересов владельцев облигаций"
    ) or (
        text
        == "Сообщение представителя владельцев облигаций о случаях неисполнения (ненадлежащего исполнения) эмитентом своих обязательств по облигациям"
    ):
        return CIRCUMSTANCE
    if text == "Неисполнение обязательств эмитента перед владельцами его эмиссионных ценных бумаг":
        return NON_FULFILLMENT
    if (
        text
        == "Выплаченные доходы или иные выплаты, причитающиеся владельцам ценных бумаг эмитента"
    ) or (text == "Выплаченные доходы по эмиссионным ценным бумагам эмитента"):
        return PAYMENT
    return PAYMENT  # fallback по умолчанию


class HandlerRegistry:
    """Реестр обработчиков по типу раскрытия."""

    def __init__(self, llm: LLMClient) -> None:
        """Собирает инстансы обработчиков с общими зависимостями."""
        self._handlers: dict[str, DisclosureHandler] = {
            PAYMENT: PaymentHandler(llm),
            CIRCUMSTANCE: CircumstanceHandler(llm),
            NON_FULFILLMENT: NonFulfillmentHandler(llm),
        }

    def get(self, event_type: str) -> DisclosureHandler:
        """Возвращает обработчик для event_type."""
        key = resolve_event_type(event_type)
        return self._handlers[key]
