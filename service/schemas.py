from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class DisclosureEventItem(BaseModel):
    """Модель события из ленты, для приёма в api."""

    agency: str | None = None
    company_id: int
    company_name: str
    event_date: datetime
    event_name: str
    file_icon_name: str | None = None
    highlighted: str
    is_corrected_by_another_event: bool
    pseudo_guid: str
    pub_date: datetime


class PaymentCategory(Enum):
    """Виды выплат."""

    COUPON_INCOME = "coupon_income"
    AMORTIZATION = "amortization"
    MATIRITY = "maturity"
    OTHER = "other"


class IssuerLLM(BaseModel):
    """Модель эммитента."""

    full_name: str
    address: str
    ogrn: str
    inn: str
    issuer_code: str
    disclosure_urls: list[str]
    event_date: str


class SecurityIdentificationLLM(BaseModel):
    """Модель бумаги."""

    registration_number: str
    registration_date: str | None
    isin: str | None
    cfi_code: str | None


class ReportingPeriodLLM(BaseModel):
    """Модель периода выплаты."""

    label: str | None
    start_date: str
    end_date: str


class PaymentPerSecurityLLM(BaseModel):
    """Выплата на одну бумагу."""

    value: float | None
    currency: str


class SecuritiesPaymentDisclosureLLM(BaseModel):
    """Модель события."""

    issuer: IssuerLLM
    securities: SecurityIdentificationLLM
    payment_categories: PaymentCategory
    reporting_period: ReportingPeriodLLM = Field(
        description="Отчетный период, за который производится выплата."
    )
    total_payment_amount: float
    total_amount_currency: str
    payment_per_security: PaymentPerSecurityLLM = Field(
        description="Размер выплаты на одну ценную бумагу."
    )

    total_securities_count: int = Field(
        description="Количество ценных бумаг, по которым производится выплата."
    )
    obligation_due_date: str = Field(
        description="Дата, до которой обязательство должно быть исполнено."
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
