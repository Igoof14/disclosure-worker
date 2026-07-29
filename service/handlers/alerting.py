from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from service.common.schemas import RiskLevel
from service.handlers.base import PendingAlert
from service.repository import (
    NotificationOutboxRepository,
    RiskSignalRepository,
    parse_llm_date,
)
from service.risk import rules


async def emit_signal(
    session: AsyncSession,
    *,
    company_id: int,
    issuer_inn: str | None,
    issuer_name: str,
    source_type: str,
    source_message_id: str,
    risk_level: RiskLevel,
    signal_type: str | None,
    summary: str,
    event_date: str | None,
    detail_table: str,
    detail_id: int,
    threshold: RiskLevel,
    isins: list[str],
    payload_extra: dict[str, Any] | None = None,
) -> PendingAlert | None:
    """Общий хвост alerting-обработчиков.

    Идемпотентно создаёт risk_signal (по source_message_id), при новом сигнале
    выше порога — ставит строку в outbox и собирает PendingAlert. Возвращает
    None, если сигнал не создан / ниже порога / алерт уже был.

    Порог здесь общесервисный: персональный порог подписчика применяет fan-out,
    он же добавляет в payload `matched_bonds` — бумаги конкретного получателя.
    """
    signal_repo = RiskSignalRepository(session)
    outbox_repo = NotificationOutboxRepository(session)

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

    if not (created and rules.meets_threshold(risk_level, threshold)):
        return None

    outbox_row = await outbox_repo.enqueue_if_absent(
        alert_key=source_message_id, risk_signal_id=signal.id
    )
    if outbox_row is None:
        return None

    payload: dict[str, Any] = {
        "alert_key": source_message_id,
        "risk_signal_id": signal.id,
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
