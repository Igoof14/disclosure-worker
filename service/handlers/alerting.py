from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.schemas import RISK_ORDER, RiskLevel
from service.config import settings
from service.handlers.base import PendingAlert
from service.repository import (
    AlertDedupRepository,
    NotificationOutboxRepository,
    RiskSignalRepository,
    parse_llm_date,
)
from service.risk import dedup, rules

logger = logging.getLogger(__name__)


async def emit_signal(
    session: AsyncSession,
    *,
    company_id: int,
    issuer_inn: str | None,
    issuer_name: str,
    source_type: str,
    source_message_id: str,
    event_id: str | None = None,
    event_url: str | None = None,
    risk_level: RiskLevel,
    signal_type: str | None,
    summary: str,
    event_date: str | None,
    detail_table: str,
    detail_id: int,
    threshold: RiskLevel,
    isins: list[str],
    case_number: str | None = None,
    payload_extra: dict[str, Any] | None = None,
) -> PendingAlert | None:
    """Общий хвост alerting-обработчиков.

    Идемпотентно создаёт risk_signal (по source_message_id), при новом сигнале
    выше порога — ставит строку в outbox и собирает PendingAlert. Возвращает
    None, если сигнал не создан / ниже порога / тема подавлена дедупом /
    алерт уже был.

    Порог здесь общесервисный: персональный порог подписчика применяет fan-out,
    он же добавляет в payload `matched_bonds` — бумаги конкретного получателя.
    """
    signal_repo = RiskSignalRepository(session)
    outbox_repo = NotificationOutboxRepository(session)
    dedup_repo = AlertDedupRepository(session)

    signal, created = await signal_repo.upsert(
        company_id=company_id,
        issuer_inn=issuer_inn,
        source_type=source_type,
        source_message_id=source_message_id,
        risk_level=risk_level,
        circumstance_type=signal_type,
        summary=summary,
        event_date=parse_llm_date(event_date),
        detail_table=detail_table,
        detail_id=detail_id,
    )

    if not created:
        return None

    dedup_key = dedup.build_key(
        source_type=source_type,
        company_id=company_id,
        issuer_inn=issuer_inn,
        signal_type=signal_type,
        case_number=case_number,
        isins=isins,
    )

    if not rules.meets_threshold(risk_level, threshold):
        # Обстоятельство устранено — забываем тему, чтобы рецидив заалертил.
        if risk_level is RiskLevel.NONE:
            await dedup_repo.reset(dedup_key)
        return None

    if settings.dedup_enabled and not await dedup_repo.claim(
        dedup_key=dedup_key,
        risk_rank=RISK_ORDER[risk_level],
        cooldown_days=dedup.cooldown_days(source_type, signal_type),
        alert_key=source_message_id,
        issuer_inn=issuer_inn,
        source_type=source_type,
        signal_type=signal_type,
    ):
        logger.info(
            "Алерт подавлен дедупом: msg=%s key=%s type=%s/%s level=%s",
            source_message_id,
            dedup_key[:16],
            source_type,
            signal_type,
            risk_level.value,
        )
        return None

    outbox_row = await outbox_repo.enqueue_if_absent(
        alert_key=source_message_id, risk_signal_id=signal.id
    )
    if outbox_row is None:
        return None

    payload: dict[str, Any] = {
        "alert_key": source_message_id,
        "risk_signal_id": signal.id,
        "event_id": event_id,
        "event_url": event_url,
        "source_type": source_type,
        "issuer_inn": issuer_inn,
        "issuer_name": issuer_name,
        "risk_level": risk_level.value,
        "signal_type": signal_type,
        "summary": summary,
        "event_date": event_date,
    }
    if payload_extra:
        payload.update(payload_extra)

    return PendingAlert(
        alert_key=source_message_id,
        outbox_id=outbox_row.id,
        risk_level=risk_level,
        issuer_inn=issuer_inn,
        isins=isins,
        payload=payload,
    )
