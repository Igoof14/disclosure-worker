from pydantic import BaseModel, Field
from enum import Enum




class PaymentCategory(str, Enum):

    DIVIDENDS = "dividends"
    COUPON_INCOME = "coupon_income"
    NOMINAL_VALUE = "nominal_value"
    OTHER = "other"


class PaymentForm(str, Enum):
    CASH = "cash"
    SECURITIES = "securities"
    OTHER_PROPERTY = "other_property"


class IssuerLLM(BaseModel):
    full_name: str
    address: str
    ogrn: str
    inn: str
    issuer_code: str
    disclosure_urls: list[str]
    event_date: str  # ISO YYYY-MM-DD


class SecurityIdentificationLLM(BaseModel):
    description: str
    registration_number: str
    registration_date: str | None
    isin: str | None
    cfi_code: str | None


class ReportingPeriodLLM(BaseModel):
    label: str | None
    start_date: str
    end_date: str


class PaymentPerSecurityLLM(BaseModel):
    coupon_income: float | None
    nominal_value_part: float | None
    dividend_per_share: float | None
    currency: str


class SignatoryLLM(BaseModel):
    position: str
    full_name: str
    power_of_attorney: str | None


class SecuritiesPaymentDisclosureLLM(BaseModel):
    issuer: IssuerLLM
    securities: SecurityIdentificationLLM

    payment_categories: list[PaymentCategory]

    reporting_period: ReportingPeriodLLM

    total_payment_amount: float
    total_amount_currency: str

    payment_per_security: PaymentPerSecurityLLM

    total_securities_count: int

    payment_form: PaymentForm

    dividend_record_date: str | None

    obligation_due_date: str

    fulfillment_percent: float | None

    fulfillment_comment: str

    signatory: SignatoryLLM

    signature_date: str

