from enum import Enum

from pydantic import BaseModel

from service.common.schemas import (
    IssuerLLM,
    PaymentCurrency,
    RiskLevel,
    SecurityIdentificationLLM,
)


class CircumstanceType(Enum):
    """Тип выявленного обстоятельства."""

    BANKRUPTCY_FILING = "bankruptcy_filing"          # подано заявление о банкротстве
    BANKRUPTCY_PROCEEDING = "bankruptcy_proceeding"  # возбуждено дело / введена процедура
    TECHNICAL_DEFAULT = "technical_default"
    DEFAULT = "default"
    LITIGATION = "litigation"                        # судебные споры
    ASSET_SEIZURE = "asset_seizure"                  # арест имущества
    ACCOUNT_FREEZE = "account_freeze"                # блокировка операций по счетам
    TAX_CLAIM = "tax_claim"
    COVENANT_BREACH = "covenant_breach"
    PVO_TERMINATION = "pvo_contract_termination"     # ПВО расторгает договор
    RATING_ACTION = "rating_action"                  # отзыв/снижение рейтинга
    RESTRUCTURING = "restructuring"
    CORPORATE_GOVERNANCE = "corporate_governance"    # собрания и т.п. (обычно шум)
    INFORMATIONAL = "informational"                  # уведомление без кредитного риска
    OTHER = "other"


class InitiatorParty(Enum):
    """Кто инициатор / источник обстоятельства."""

    ISSUER = "issuer"                 # сам эмитент (self-filing — сильный сигнал)
    CREDITOR = "creditor"
    PVO = "pvo"
    TAX_AUTHORITY = "tax_authority"
    COURT = "court"
    OTHER = "other"


class Circumstance(BaseModel):
    """Одно выявленное обстоятельство."""

    circumstance_type: CircumstanceType
    summary: str
    initiator: InitiatorParty
    concerns_issuer_directly: bool
    circumstance_resolved: bool
    is_monetary_default: bool
    amount: float | None
    currency: PaymentCurrency | None
    court_case_number: str | None
    event_date: str | None
    llm_risk_level: RiskLevel
    llm_risk_rationale: str


class CircumstanceDisclosureLLM(BaseModel):
    """Модель раскрытия о выявлении обстоятельств."""

    issuer: IssuerLLM
    securities: list[SecurityIdentificationLLM]
    circumstances: list[Circumstance]
