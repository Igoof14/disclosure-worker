from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from service.common.schemas import IssuerLLM, RiskLevel
from service.handlers.circumstance_schemas import Circumstance
from service.handlers.non_fulfillment_schemas import NonFulfillment
from service.handlers.payment_schemas import SecuritiesPaymentDisclosureLLM
from service.models import (
    AlertDedupState,
    Company,
    DisclosureCircumstance,
    DisclosureDefault,
    NotificationOutbox,
    NotificationStatus,
    Payment,
    RiskSignal,
)


class CompanyRepository:
    """Репозиторий для работы с компаниями-эмитентами."""

    def __init__(self, session: AsyncSession) -> None:
        """Сохраняет сессию."""
        self._session = session

    async def get_by_inn(self, inn: str) -> Company | None:
        """Возвращает компанию по ИНН либо None."""
        stmt = select(Company).where(Company.inn == inn)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert_from_llm(self, issuer: IssuerLLM) -> Company:
        """Создаёт компанию или обновляет существующую по ИНН."""
        disclosure_url = issuer.disclosure_urls[0] if issuer.disclosure_urls else None

        values = {
            "full_name": issuer.full_name,
            "address": issuer.address,
            "ogrn": issuer.ogrn,
            "inn": issuer.inn,
            "issuer_code": issuer.issuer_code,
            "disclosure_url": disclosure_url,
        }

        stmt = (
            pg_insert(Company)
            .values(**values)
            .on_conflict_do_update(
                index_elements=[Company.inn],
                set_={
                    "full_name": values["full_name"],
                    "address": values["address"],
                    "ogrn": values["ogrn"],
                    "issuer_code": values["issuer_code"],
                    "disclosure_url": values["disclosure_url"],
                },
            )
            .returning(Company)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one()


class PaymentRepository:
    """Репозиторий для работы с выплатами."""

    def __init__(self, session: AsyncSession) -> None:
        """Сохраняет сессию."""
        self._session = session

    def build_from_llm(
        self,
        payment: SecuritiesPaymentDisclosureLLM,
        company_id: int,
        *,
        event_id: str | None = None,
        event_url: str | None = None,
    ) -> Payment:
        """Собирает ORM-объект Payment из LLM-схемы. Без flush/commit."""
        issuer = payment.issuer
        securities = payment.securities
        period = payment.reporting_period
        per_security = payment.payment_per_security

        return Payment(
            company_id=company_id,
            event_id=event_id,
            event_url=event_url,
            inn=issuer.inn,
            event_date=parse_llm_date(issuer.event_date),
            registration_number=securities.registration_number,
            registration_date=parse_llm_date(securities.registration_date),
            isin=securities.isin,
            cfi_code=securities.cfi_code,
            payment_category=payment.payment_category,  # см. примечание ниже
            reporting_period_label=period.label,
            reporting_period_start=parse_llm_date(period.start_date),
            reporting_period_end=parse_llm_date(period.end_date),
            total_payment_amount=payment.total_payment_amount,
            total_amount_currency=payment.total_amount_currency,
            total_securities_count=payment.total_securities_count,
            payment_per_security_value=per_security.value,
            payment_per_security_currency=per_security.currency,
            obligation_due_date=parse_llm_date(payment.obligation_due_date),
            fulfillment_percent=payment.fulfillment_percent,
            fulfillment_comment=payment.fulfillment_comment,
        )

    async def save_many(self, payments: list[Payment]) -> None:
        """Сохраняет список выплат без проверки на дубли (flush, без commit)."""
        self._session.add_all(payments)
        await self._session.flush()


class CircumstanceRepository:
    """Репозиторий detail-таблицы обстоятельств."""

    def __init__(self, session: AsyncSession) -> None:
        """Сохраняет сессию."""
        self._session = session

    async def save(
        self,
        circumstance: Circumstance,
        *,
        company_id: int,
        source_message_id: str,
        event_id: str | None = None,
        event_url: str | None = None,
        isins: list[str],
        final_risk_level: RiskLevel,
    ) -> DisclosureCircumstance:
        """Сохраняет обстоятельство и возвращает строку с присвоенным id."""
        row = DisclosureCircumstance(
            company_id=company_id,
            source_message_id=source_message_id,
            event_id=event_id,
            event_url=event_url,
            isins=isins,
            circumstance_type=circumstance.circumstance_type.value,
            summary=circumstance.summary,
            initiator=circumstance.initiator.value,
            concerns_issuer_directly=circumstance.concerns_issuer_directly,
            circumstance_resolved=circumstance.circumstance_resolved,
            is_monetary_default=circumstance.is_monetary_default,
            amount=circumstance.amount,
            currency=circumstance.currency.value if circumstance.currency else None,
            court_case_number=circumstance.court_case_number,
            event_date=parse_llm_date(circumstance.event_date),
            llm_risk_level=circumstance.llm_risk_level.value,
            llm_risk_rationale=circumstance.llm_risk_rationale,
            final_risk_level=final_risk_level.value,
        )
        self._session.add(row)
        await self._session.flush()
        return row


class DefaultRepository:
    """Репозиторий detail-таблицы неисполнения обязательств."""

    def __init__(self, session: AsyncSession) -> None:
        """Сохраняет сессию."""
        self._session = session

    async def save(
        self,
        nf: NonFulfillment,
        *,
        company_id: int,
        source_message_id: str,
        event_id: str | None = None,
        event_url: str | None = None,
        isins: list[str],
        final_risk_level: RiskLevel,
    ) -> DisclosureDefault:
        """Сохраняет неисполнение и возвращает строку с присвоенным id."""
        row = DisclosureDefault(
            company_id=company_id,
            source_message_id=source_message_id,
            event_id=event_id,
            event_url=event_url,
            isins=isins,
            obligation_type=nf.obligation_type.value,
            default_kind=nf.default_kind.value,
            is_partial=nf.is_partial,
            obligation_amount=nf.obligation_amount,
            unfulfilled_amount=nf.unfulfilled_amount,
            currency=nf.currency.value,
            reason=nf.reason,
            due_date=parse_llm_date(nf.due_date),
            planned_fulfillment_date=parse_llm_date(nf.planned_fulfillment_date),
            tech_default_start=parse_llm_date(nf.tech_default_start),
            tech_default_end=parse_llm_date(nf.tech_default_end),
            llm_risk_level=nf.llm_risk_level.value,
            llm_risk_rationale=nf.llm_risk_rationale,
            final_risk_level=final_risk_level.value,
        )
        self._session.add(row)
        await self._session.flush()
        return row


class RiskSignalRepository:
    """Репозиторий нормализованных риск-сигналов."""

    def __init__(self, session: AsyncSession) -> None:
        """Сохраняет сессию."""
        self._session = session

    async def upsert(
        self,
        *,
        company_id: int,
        issuer_inn: str | None,
        source_type: str,
        source_message_id: str,
        risk_level: RiskLevel,
        circumstance_type: str | None,
        summary: str,
        event_date: date | None,
        detail_table: str,
        detail_id: int,
    ) -> tuple[RiskSignal, bool]:
        """Идемпотентно создаёт сигнал по source_message_id.

        Возвращает (signal, created). created=False, если сигнал уже существовал.
        """
        stmt = (
            pg_insert(RiskSignal)
            .values(
                company_id=company_id,
                issuer_inn=issuer_inn,
                source_type=source_type,
                source_message_id=source_message_id,
                risk_level=risk_level,
                circumstance_type=circumstance_type,
                summary=summary,
                event_date=event_date,
                detail_table=detail_table,
                detail_id=detail_id,
            )
            .on_conflict_do_nothing(index_elements=[RiskSignal.source_message_id])
            .returning(RiskSignal)
        )
        result = await self._session.execute(stmt)
        created = result.scalar_one_or_none()
        if created is not None:
            return created, True

        existing = await self._session.execute(
            select(RiskSignal).where(RiskSignal.source_message_id == source_message_id)
        )
        return existing.scalar_one(), False


class NotificationOutboxRepository:
    """Репозиторий леджера уведомлений."""

    def __init__(self, session: AsyncSession) -> None:
        """Сохраняет сессию."""
        self._session = session

    async def enqueue_if_absent(
        self, *, alert_key: str, risk_signal_id: int
    ) -> NotificationOutbox | None:
        """Ставит строку в outbox, если alert_key ещё не встречался.

        Возвращает новую строку либо None, если алерт уже был поставлен.
        """
        stmt = (
            pg_insert(NotificationOutbox)
            .values(alert_key=alert_key, risk_signal_id=risk_signal_id)
            .on_conflict_do_nothing(index_elements=[NotificationOutbox.alert_key])
            .returning(NotificationOutbox)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def mark_enqueued(self, outbox_id: int) -> None:
        """Помечает строку как поставленную в очередь (status=enqueued)."""
        stmt = (
            update(NotificationOutbox)
            .where(NotificationOutbox.id == outbox_id)
            .values(status=NotificationStatus.ENQUEUED, enqueued_at=datetime.now(UTC))
        )
        await self._session.execute(stmt)


class AlertDedupRepository:
    """Репозиторий состояния тем алертов (content-дедуп)."""

    def __init__(self, session: AsyncSession) -> None:
        """Сохраняет сессию."""
        self._session = session

    async def claim(
        self,
        *,
        dedup_key: str,
        risk_rank: int,
        cooldown_days: int,
        alert_key: str,
        issuer_inn: str | None,
        source_type: str,
        signal_type: str | None,
        now: datetime | None = None,
    ) -> bool:
        """Пытается занять право на алерт по теме.

        Одним стейтментом, чтобы два параллельных воркера не разослали повтор
        обоюдно: право получает тот, чей UPDATE прошёл по WHERE.

        Returns:
            True — алертим (тема новая, эскалация или истёк cooldown);
            False — подавлено, счётчики темы обновлены.

        """
        now = now or datetime.now(UTC)

        stmt = pg_insert(AlertDedupState).values(
            dedup_key=dedup_key,
            last_risk_rank=risk_rank,
            last_alerted_at=now,
            last_alert_key=alert_key,
            issuer_inn=issuer_inn,
            source_type=source_type,
            signal_type=signal_type,
            last_seen_at=now,
            seen_count=1,
            suppressed_count=0,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[AlertDedupState.dedup_key],
            set_={
                "last_risk_rank": stmt.excluded.last_risk_rank,
                "last_alerted_at": stmt.excluded.last_alerted_at,
                "last_alert_key": stmt.excluded.last_alert_key,
                "last_seen_at": stmt.excluded.last_seen_at,
                "seen_count": AlertDedupState.seen_count + 1,
            },
            where=or_(
                # Риск вырос — тема заслуживает повторного алерта немедленно.
                AlertDedupState.last_risk_rank < risk_rank,
                # Тема тянется дольше cooldown — напоминаем, что не рассосалось.
                AlertDedupState.last_alerted_at < now - timedelta(days=cooldown_days),
            ),
        ).returning(AlertDedupState.id)

        result = await self._session.execute(stmt)
        if result.scalar_one_or_none() is not None:
            return True

        # WHERE не прошёл → DO UPDATE не выполнился вовсе, счётчики обновляем сами.
        await self._session.execute(
            update(AlertDedupState)
            .where(AlertDedupState.dedup_key == dedup_key)
            .values(
                last_seen_at=now,
                seen_count=AlertDedupState.seen_count + 1,
                suppressed_count=AlertDedupState.suppressed_count + 1,
            )
        )
        return False

    async def reset(self, dedup_key: str) -> None:
        """Забывает тему: обстоятельство устранено, рецидив должен заалертить."""
        await self._session.execute(
            delete(AlertDedupState).where(AlertDedupState.dedup_key == dedup_key)
        )


_NULL_LIKE_DATES = {"null", "none", "nan", "n/a", "-", "нет", "не указана", "не указано"}


def parse_llm_date(value: str | None) -> date | None:
    """Парсит дату из строки LLM в разных распространённых форматах."""
    if not value:
        return None

    value = value.strip()
    if value.lower() in _NULL_LIKE_DATES:
        return None

    formats = ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y")
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue

    raise ValueError(f"Не удалось распарсить дату: {value!r}")
