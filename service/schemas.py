from enum import Enum

from pydantic import BaseModel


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
    reporting_period: ReportingPeriodLLM
    total_payment_amount: float
    total_amount_currency: str
    payment_per_security: PaymentPerSecurityLLM
    total_securities_count: int
    obligation_due_date: str
    fulfillment_percent: float | None
    fulfillment_comment: str


class CollectionSecuritiesPaymentDisclosureLLM(BaseModel):
    """Модель колекции событий."""

    SecuritiesPayments: list[SecuritiesPaymentDisclosureLLM]
