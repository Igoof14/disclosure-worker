from pydantic import BaseModel, Field

from service.common.schemas import (
    IssuerLLM,
    PaymentCategory,
    PaymentCurrency,
    SecurityIdentificationLLM,
)


class ReportingPeriodLLM(BaseModel):
    """Модель периода выплаты."""

    label: str | None = Field(
        description="Номер отчетного(купонного) периода, например: 24 (двадцать четвертый) купонный период"
    )
    start_date: str | None = Field(
        default=None,
        description=(
            "Старт отчетного(купонного) периода в формате YYYY-MM-DD, "
            "например: дата начала купонного периода 22.06.2026 -> 2026-06-22. "
            "Если дата в документе не указана — верни null."
        ),
    )
    end_date: str | None = Field(
        default=None,
        description=(
            "Конец отчетного(купонного) периода в формате YYYY-MM-DD, "
            "например: дата окончания купонного периода 22.07.2026 -> 2026-07-22. "
            "Если дата в документе не указана — верни null."
        ),
    )


class PaymentPerSecurityLLM(BaseModel):
    """Выплата на одну бумагу."""

    value: float | None
    currency: str


class SecuritiesPaymentDisclosureLLM(BaseModel):
    """Модель события."""

    issuer: IssuerLLM
    securities: SecurityIdentificationLLM
    payment_category: PaymentCategory
    reporting_period: ReportingPeriodLLM = Field(
        description="Отчетный период, за который производится выплата."
    )
    total_payment_amount: float
    total_amount_currency: PaymentCurrency
    payment_per_security: PaymentPerSecurityLLM = Field(
        description="Размер выплаты на одну ценную бумагу."
    )

    total_securities_count: int = Field(
        description="Количество ценных бумаг, по которым производится выплата."
    )
    obligation_due_date: str | None = Field(
        default=None,
        description=(
            "Дата, до которой обязательство должно быть исполнено, "
            "в формате YYYY-MM-DD. Если дата не указана — верни null."
        ),
    )
    fulfillment_percent: float | None = Field(
        default=None, description="Процент исполнения обязательства."
    )
    fulfillment_comment: str = Field(
        description="Комментарий о причинах полного или частичного исполнения обязательства."
    )


class CollectionSecuritiesPaymentDisclosureLLM(BaseModel):
    """Модель колекции событий."""

    SecuritiesPayments: list[SecuritiesPaymentDisclosureLLM]
