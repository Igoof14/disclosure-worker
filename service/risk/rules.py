"""Детерминированная свёртка обстоятельства в уровень риска дефолта.

LLM отдаёт объективные факты и свою оценку; финальный уровень считает эта
таблица. Так маппинг тюнится без промпта и покрывается юнит-тестами.
"""

from service.common.schemas import RISK_ORDER, RiskLevel
from service.handlers.circumstance_schemas import (
    Circumstance,
    CircumstanceType,
    InitiatorParty,
)
from service.handlers.non_fulfillment_schemas import (
    DefaultKind,
    NonFulfillment,
    ObligationType,
)

# Обстоятельства, которые сами по себе не про кредитный риск эмитента.
NOISE_TYPES: set[CircumstanceType] = {
    CircumstanceType.CORPORATE_GOVERNANCE,
    CircumstanceType.INFORMATIONAL,
}

# Терминальные состояния: завершение отдельного эпизода (resolved) не «излечивает»
# эмитента, поэтому флаг circumstance_resolved для них игнорируется.
TERMINAL_TYPES: set[CircumstanceType] = {
    CircumstanceType.BANKRUPTCY_PROCEEDING,
    CircumstanceType.DEFAULT,
}

# Базовый уровень риска по типу обстоятельства.
BASE: dict[CircumstanceType, RiskLevel] = {
    CircumstanceType.BANKRUPTCY_PROCEEDING: RiskLevel.CRITICAL,
    CircumstanceType.DEFAULT: RiskLevel.CRITICAL,
    CircumstanceType.BANKRUPTCY_FILING: RiskLevel.HIGH,
    CircumstanceType.TECHNICAL_DEFAULT: RiskLevel.HIGH,
    CircumstanceType.ASSET_SEIZURE: RiskLevel.HIGH,
    CircumstanceType.ACCOUNT_FREEZE: RiskLevel.HIGH,
    CircumstanceType.LITIGATION: RiskLevel.MEDIUM,
    CircumstanceType.RATING_ACTION: RiskLevel.MEDIUM,
    CircumstanceType.TAX_CLAIM: RiskLevel.MEDIUM,
    CircumstanceType.COVENANT_BREACH: RiskLevel.MEDIUM,
    CircumstanceType.RESTRUCTURING: RiskLevel.MEDIUM,
    CircumstanceType.PVO_TERMINATION: RiskLevel.LOW,
}

_ORDERED: list[RiskLevel] = sorted(RISK_ORDER, key=lambda level: RISK_ORDER[level])


def bump(level: RiskLevel, delta: int) -> RiskLevel:
    """Сдвигает уровень на `delta` ступеней в пределах шкалы."""
    idx = RISK_ORDER[level] + 1  # индекс в _ORDERED (NOISE=-1 -> 0)
    new_idx = max(0, min(len(_ORDERED) - 1, idx + delta))
    return _ORDERED[new_idx]


def max_level(a: RiskLevel, b: RiskLevel) -> RiskLevel:
    """Возвращает более высокий из двух уровней."""
    return a if RISK_ORDER[a] >= RISK_ORDER[b] else b


def meets_threshold(level: RiskLevel, threshold: RiskLevel) -> bool:
    """Возвращает True, если `level` не ниже порога `threshold`."""
    return RISK_ORDER[level] >= RISK_ORDER[threshold]


def assess(c: Circumstance) -> RiskLevel:
    """Считает финальный уровень риска для обстоятельства."""
    if c.circumstance_type in NOISE_TYPES:
        return RiskLevel.NOISE
    if not c.concerns_issuer_directly:
        return RiskLevel.NOISE
    if c.circumstance_resolved and c.circumstance_type not in TERMINAL_TYPES:
        return RiskLevel.NONE

    base = BASE.get(c.circumstance_type, RiskLevel.MEDIUM)
    if (
        c.circumstance_type == CircumstanceType.BANKRUPTCY_FILING
        and c.initiator == InitiatorParty.ISSUER
    ):
        base = bump(base, 1)

    return max_level(base, c.llm_risk_level)


def assess_non_fulfillment(nf: NonFulfillment) -> RiskLevel:
    """Считает уровень риска для неисполнения обязательств (пол = HIGH)."""
    if nf.obligation_type == ObligationType.MATURITY:
        base = RiskLevel.CRITICAL  # дефолт по номиналу = потеря тела
    elif nf.default_kind == DefaultKind.FULL:
        base = RiskLevel.CRITICAL  # полный дефолт / cure истёк
    else:
        base = RiskLevel.HIGH      # техдефолт по купону/частичному погашению

    return max_level(base, nf.llm_risk_level)
