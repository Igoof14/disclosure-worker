from enum import Enum

from pydantic import BaseModel

from service.common.schemas import (
    IssuerLLM,
    PaymentCurrency,
    RiskLevel,
    SecurityIdentificationLLM,
)


class ObligationType(Enum):
    """Тип неисполненного обязательства."""

    COUPON = "coupon"                          # купонный доход
    MATURITY = "maturity"                      # выплата номинала (погашение)
    PARTIAL_AMORTIZATION = "partial_amortization"  # частичное погашение номинала
    OTHER = "other"


class DefaultKind(Enum):
    """Вид дефолта."""

    TECHNICAL = "technical"   # технический дефолт, cure-период активен
    FULL = "default"          # полный дефолт / cure истёк


class NonFulfillment(BaseModel):
    """Одно неисполненное обязательство эмитента."""

    obligation_type: ObligationType
    default_kind: DefaultKind
    is_partial: bool
    obligation_amount: float | None
    unfulfilled_amount: float | None
    currency: PaymentCurrency
    due_date: str | None
    reason: str
    planned_fulfillment_date: str | None
    tech_default_start: str | None
    tech_default_end: str | None
    llm_risk_level: RiskLevel
    llm_risk_rationale: str


class NonFulfillmentDisclosureLLM(BaseModel):
    """Модель раскрытия о неисполнении обязательств эмитента."""

    issuer: IssuerLLM
    securities: list[SecurityIdentificationLLM]
    items: list[NonFulfillment]
