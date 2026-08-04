from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class DisclosureEventItem(BaseModel):
    """Модель события из ленты, для приёма в api."""

    published_at: datetime
    message_id: str
    event_id: str | None = None
    event_url: str | None = None
    company: str
    event_type: str
    isin_codes: list
    raw_text: str


class PaymentCurrency(Enum):
    """Валюты."""

    RUB = "rub"
    USD = "usd"
    CNY = "cny"
    EUR = "eur"


class PaymentCategory(Enum):
    """Виды выплат."""

    COUPON_INCOME = "coupon_income"
    AMORTIZATION = "amortization"
    MATIRITY = "maturity"
    OTHER = "other"


class RiskLevel(Enum):
    """Уровень риска дефолта. Порядковый; сравнение через RISK_ORDER."""

    NOISE = "noise"        # не про кредитный риск эмитента → активный сигнал не создаём
    NONE = "none"          # релевантно, но риск отсутствует/устранён
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


RISK_ORDER: dict[RiskLevel, int] = {
    RiskLevel.NOISE: -1,
    RiskLevel.NONE: 0,
    RiskLevel.LOW: 1,
    RiskLevel.MEDIUM: 2,
    RiskLevel.HIGH: 3,
    RiskLevel.CRITICAL: 4,
}


class IssuerLLM(BaseModel):
    """Модель эммитента."""

    full_name: str
    address: str
    ogrn: str
    inn: str
    issuer_code: str
    disclosure_urls: list[str]
    event_date: str | None = None


class SecurityIdentificationLLM(BaseModel):
    """Модель бумаги."""

    registration_number: str
    registration_date: str | None
    isin: str | None
    cfi_code: str | None
