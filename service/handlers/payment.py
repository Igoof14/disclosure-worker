from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.llm_client import LLMClient
from service.common.schemas import DisclosureEventItem
from service.handlers.base import PendingAlert
from service.handlers.payment_schemas import CollectionSecuritiesPaymentDisclosureLLM
from service.models import Company, Payment
from service.prompts.payment import PAYMENT_PROMPT
from service.repository import CompanyRepository, PaymentRepository

logger = logging.getLogger(__name__)


class PaymentHandler:
    """Обработчик раскрытий о выплатах по облигациям."""

    def __init__(self, llm: LLMClient) -> None:
        """Сохраняет LLM-клиент."""
        self._llm = llm

    async def handle(
        self, event: DisclosureEventItem, session: AsyncSession
    ) -> list[PendingAlert]:
        """Разбирает выплаты и сохраняет их (поведение как раньше)."""
        text = event.raw_text
        if not text:
            return []

        result = await self._llm.parse(
            text,
            prompt=PAYMENT_PROMPT,
            schema=CollectionSecuritiesPaymentDisclosureLLM,
        )
        if not result or not result.SecuritiesPayments:
            return []

        company_repo = CompanyRepository(session)
        payment_repo = PaymentRepository(session)

        companies_cache: dict[str, Company] = {}
        payments_to_save: list[Payment] = []

        for item in result.SecuritiesPayments:
            inn = item.issuer.inn
            if inn not in companies_cache:
                companies_cache[inn] = await company_repo.upsert_from_llm(item.issuer)
            company = companies_cache[inn]
            payments_to_save.append(
                payment_repo.build_from_llm(
                    item,
                    company_id=company.id,
                    event_id=event.event_id,
                    event_url=event.event_url,
                )
            )

        await payment_repo.save_many(payments_to_save)
        return []
