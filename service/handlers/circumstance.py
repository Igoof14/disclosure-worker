from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.llm_client import LLMClient
from service.common.schemas import DisclosureEventItem, RiskLevel
from service.config import settings
from service.handlers.base import NotificationTask
from service.handlers.circumstance_schemas import CircumstanceDisclosureLLM
from service.prompts.circumstance import CIRCUMSTANCE_PROMPT
from service.repository import (
    CircumstanceRepository,
    CompanyRepository,
    NotificationOutboxRepository,
    RiskSignalRepository,
    parse_llm_date,
)
from service.risk import rules

logger = logging.getLogger(__name__)

SOURCE_TYPE = "circumstance"
DETAIL_TABLE = "disclosure_circumstances"


class CircumstanceHandler:
    """Обработчик раскрытий о выявлении обстоятельств."""

    def __init__(self, llm: LLMClient) -> None:
        """Сохраняет LLM-клиент."""
        self._llm = llm

    async def handle(
        self, event: DisclosureEventItem, session: AsyncSession
    ) -> list[NotificationTask]:
        """Разбирает обстоятельства, считает риск, ставит алерт в outbox.

        Один раскрытие = один агрегированный риск-сигнал (по max уровню среди
        не-NOISE обстоятельств) = максимум один алерт. Детали пишутся всегда.
        """
        text = event.raw_text
        if not text:
            return []

        result = await self._llm.parse(
            text, prompt=CIRCUMSTANCE_PROMPT, schema=CircumstanceDisclosureLLM
        )
        if not result or not result.circumstances:
            return []

        company_repo = CompanyRepository(session)
        circ_repo = CircumstanceRepository(session)
        signal_repo = RiskSignalRepository(session)
        outbox_repo = NotificationOutboxRepository(session)

        company = await company_repo.upsert_from_llm(result.issuer)
        isins = [s.isin for s in result.securities if s.isin]

        threshold = RiskLevel(settings.alert_threshold)

        primary_detail_id: int | None = None
        primary_level = RiskLevel.NOISE
        primary_type: str | None = None
        primary_summary: str | None = None
        primary_event_date: str | None = None

        for c in result.circumstances:
            final = rules.assess(c)
            if final != c.llm_risk_level:
                logger.info(
                    "risk mismatch: rules=%s llm=%s type=%s msg=%s",
                    final.value,
                    c.llm_risk_level.value,
                    c.circumstance_type.value,
                    event.message_id,
                )

            detail = await circ_repo.save(
                c,
                company_id=company.id,
                source_message_id=event.message_id,
                isins=isins,
                final_risk_level=final,
            )

            # Выбираем «главное» обстоятельство — с максимальным уровнем риска.
            if rules.max_level(final, primary_level) == final and final != primary_level:
                primary_level = final
                primary_detail_id = detail.id
                primary_type = c.circumstance_type.value
                primary_summary = c.summary
                primary_event_date = c.event_date

        # Только шум → активный сигнал не создаём.
        if primary_level == RiskLevel.NOISE or primary_detail_id is None:
            return []

        signal, created = await signal_repo.upsert(
            company_id=company.id,
            issuer_inn=result.issuer.inn,
            source_type=SOURCE_TYPE,
            source_message_id=event.message_id,
            risk_level=primary_level,
            circumstance_type=primary_type,
            summary=primary_summary or "",
            event_date=parse_llm_date(primary_event_date),
            detail_table=DETAIL_TABLE,
            detail_id=primary_detail_id,
        )

        if not (created and rules.meets_threshold(primary_level, threshold)):
            return []

        outbox_row = await outbox_repo.enqueue_if_absent(
            alert_key=event.message_id, risk_signal_id=signal.id
        )
        if outbox_row is None:
            return []

        payload = {
            "alert_key": event.message_id,
            "risk_signal_id": signal.id,
            "source_type": SOURCE_TYPE,
            "issuer_inn": result.issuer.inn,
            "issuer_name": result.issuer.full_name,
            "isins": isins,
            "risk_level": primary_level.value,
            "circumstance_type": primary_type,
            "summary": primary_summary or "",
            "event_date": primary_event_date,
        }
        return [
            NotificationTask(
                alert_key=event.message_id,
                outbox_id=outbox_row.id,
                payload=payload,
            )
        ]
