from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from service.models import Company, Payment
from service.schemas import IssuerLLM, SecuritiesPaymentDisclosureLLM


class CompanyRepository:
    """Репозиторий для работы с компаниями-эмитентами."""

    def __init__(self, session: AsyncSession) -> None:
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
        self._session = session

    def build_from_llm(self, payment: SecuritiesPaymentDisclosureLLM, company_id: int) -> Payment:
        """Собирает ORM-объект Payment из LLM-схемы. Без flush/commit."""
        issuer = payment.issuer
        securities = payment.securities
        period = payment.reporting_period
        per_security = payment.payment_per_security

        return Payment(
            company_id=company_id,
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


def parse_llm_date(value: str | None) -> date | None:
    """Парсит дату из строки LLM в разных распространённых форматах."""
    if not value:
        return None

    formats = ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y")
    for fmt in formats:
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue

    raise ValueError(f"Не удалось распарсить дату: {value!r}")
