from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.llm_client import LLMClient
from service.common.schemas import DisclosureEventItem, RiskLevel
from service.config import settings
from service.handlers.alerting import emit_signal
from service.handlers.base import PendingAlert
from service.handlers.circumstance_schemas import CircumstanceDisclosureLLM
from service.prompts.circumstance import CIRCUMSTANCE_PROMPT
from service.repository import CircumstanceRepository, CompanyRepository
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
    ) -> list[PendingAlert]:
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

        company = await company_repo.upsert_from_llm(result.issuer)
        isins = [s.isin for s in result.securities if s.isin]

        primary_detail_id: int | None = None
        primary_level = RiskLevel.NOISE
        primary_type: str | None = None
        primary_summary: str | None = None
        primary_event_date: str | None = None
        primary_case_number: str | None = None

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
                event_id=event.event_id,
                event_url=event.event_url,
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
                primary_case_number = c.court_case_number

        # Только шум → активный сигнал не создаём.
        if primary_level == RiskLevel.NOISE or primary_detail_id is None:
            return []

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
            signal_type=primary_type,
            summary=primary_summary or "",
            event_date=primary_event_date,
            detail_table=DETAIL_TABLE,
            detail_id=primary_detail_id,
            threshold=RiskLevel(settings.alert_threshold),
            isins=isins,
            # Разные дела одного эмитента — разные темы, склеивать их нельзя.
            case_number=primary_case_number,
            payload_extra={"circumstance_type": primary_type},
        )
        return [task] if task is not None else []
