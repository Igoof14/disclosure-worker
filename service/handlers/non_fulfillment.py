from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.llm_client import LLMClient
from service.common.schemas import DisclosureEventItem, RiskLevel
from service.config import settings
from service.handlers.alerting import emit_signal
from service.handlers.base import PendingAlert
from service.handlers.non_fulfillment_schemas import NonFulfillmentDisclosureLLM
from service.prompts.non_fulfillment import NON_FULFILLMENT_PROMPT
from service.repository import CompanyRepository, DefaultRepository
from service.risk import rules

logger = logging.getLogger(__name__)

SOURCE_TYPE = "default"
DETAIL_TABLE = "disclosure_defaults"


class NonFulfillmentHandler:
    """Обработчик раскрытий о неисполнении обязательств эмитента."""

    def __init__(self, llm: LLMClient) -> None:
        """Сохраняет LLM-клиент."""
        self._llm = llm

    async def handle(
        self, event: DisclosureEventItem, session: AsyncSession
    ) -> list[PendingAlert]:
        """Разбирает неисполнение, считает риск, ставит алерт в outbox.

        Одно раскрытие = один агрегированный риск-сигнал (max по items) =
        максимум один алерт. Детали пишутся всегда.
        """
        text = event.raw_text
        if not text:
            return []

        result = await self._llm.parse(
            text, prompt=NON_FULFILLMENT_PROMPT, schema=NonFulfillmentDisclosureLLM
        )
        if not result or not result.items:
            return []

        company_repo = CompanyRepository(session)
        default_repo = DefaultRepository(session)

        company = await company_repo.upsert_from_llm(result.issuer)
        isins = [s.isin for s in result.securities if s.isin]

        primary_detail_id: int | None = None
        primary_level = RiskLevel.NOISE
        primary_obligation: str | None = None
        primary_default_kind: str | None = None
        primary_unfulfilled: float | None = None
        primary_currency: str | None = None

        for nf in result.items:
            final = rules.assess_non_fulfillment(nf)
            detail = await default_repo.save(
                nf,
                company_id=company.id,
                source_message_id=event.message_id,
                event_id=event.event_id,
                event_url=event.event_url,
                isins=isins,
                final_risk_level=final,
            )
            # Главный item — с максимальным уровнем риска.
            if rules.max_level(final, primary_level) == final and final != primary_level:
                primary_level = final
                primary_detail_id = detail.id
                primary_obligation = nf.obligation_type.value
                primary_default_kind = nf.default_kind.value
                primary_unfulfilled = nf.unfulfilled_amount
                primary_currency = nf.currency.value

        if primary_detail_id is None:
            return []

        summary = (
            f"Неисполнение обязательства ({primary_obligation}, {primary_default_kind})"
        )
        task = await emit_signal(
            session,
            company_id=company.id,
            issuer_inn=result.issuer.inn,
            issuer_name=result.issuer.full_name,
            source_type=SOURCE_TYPE,
            source_message_id=event.message_id,
            event_id=event.event_id,
            event_url=event.event_url,
            risk_level=primary_level,
            signal_type=primary_obligation,
            summary=summary,
            event_date=result.issuer.event_date,
            detail_table=DETAIL_TABLE,
            detail_id=primary_detail_id,
            threshold=RiskLevel(settings.alert_threshold),
            isins=isins,
            payload_extra={
                "obligation_type": primary_obligation,
                "default_kind": primary_default_kind,
                "unfulfilled_amount": primary_unfulfilled,
                # Без валюты бот подписал бы любую сумму рублём.
                "currency": primary_currency,
            },
        )
        return [task] if task is not None else []
