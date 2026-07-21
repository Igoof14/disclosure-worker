"""Юнит-тесты свёртки риска. Без БД и без LLM."""

from service.common.schemas import PaymentCurrency, RiskLevel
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
from service.risk import rules


def make(
    ctype: CircumstanceType,
    *,
    initiator: InitiatorParty = InitiatorParty.OTHER,
    concerns_issuer_directly: bool = True,
    circumstance_resolved: bool = False,
    is_monetary_default: bool = False,
    llm_risk_level: RiskLevel = RiskLevel.NONE,
) -> Circumstance:
    """Фабрика Circumstance с разумными дефолтами для тестов."""
    return Circumstance(
        circumstance_type=ctype,
        summary="test",
        initiator=initiator,
        concerns_issuer_directly=concerns_issuer_directly,
        circumstance_resolved=circumstance_resolved,
        is_monetary_default=is_monetary_default,
        amount=None,
        currency=PaymentCurrency.RUB,
        court_case_number=None,
        event_date=None,
        llm_risk_level=llm_risk_level,
        llm_risk_rationale="test",
    )


def test_corporate_governance_is_noise():
    # text7: собрание акционеров
    assert rules.assess(make(CircumstanceType.CORPORATE_GOVERNANCE)) == RiskLevel.NOISE


def test_informational_is_noise():
    assert rules.assess(make(CircumstanceType.INFORMATIONAL)) == RiskLevel.NOISE


def test_third_party_is_noise():
    # text8, часть про банкротство физлица — не про эмитента
    c = make(CircumstanceType.BANKRUPTCY_FILING, concerns_issuer_directly=False)
    assert rules.assess(c) == RiskLevel.NOISE


def test_resolved_is_none():
    c = make(CircumstanceType.TECHNICAL_DEFAULT, circumstance_resolved=True)
    assert rules.assess(c) == RiskLevel.NONE


def test_resolved_does_not_downgrade_terminal():
    # text5: bankruptcy_proceeding с resolved=True (завершился один суд) —
    # эмитент всё ещё банкрот, сигнал гасить нельзя.
    c = make(
        CircumstanceType.BANKRUPTCY_PROCEEDING,
        circumstance_resolved=True,
        llm_risk_level=RiskLevel.CRITICAL,
    )
    assert rules.assess(c) == RiskLevel.CRITICAL


def test_self_filed_bankruptcy_is_critical():
    # text1: эмитент сам подал на банкротство → HIGH + bump = CRITICAL
    c = make(
        CircumstanceType.BANKRUPTCY_FILING,
        initiator=InitiatorParty.ISSUER,
        llm_risk_level=RiskLevel.HIGH,
    )
    assert rules.assess(c) == RiskLevel.CRITICAL


def test_creditor_bankruptcy_filing_is_high():
    # text8: кредитор заявил о намерении → HIGH без bump
    c = make(CircumstanceType.BANKRUPTCY_FILING, initiator=InitiatorParty.CREDITOR)
    assert rules.assess(c) == RiskLevel.HIGH


def test_bankruptcy_proceeding_is_critical():
    # text5/text11: уже конкурсное производство
    assert (
        rules.assess(make(CircumstanceType.BANKRUPTCY_PROCEEDING)) == RiskLevel.CRITICAL
    )


def test_technical_default_is_high():
    # text4: техдефолт по купону
    assert rules.assess(make(CircumstanceType.TECHNICAL_DEFAULT)) == RiskLevel.HIGH


def test_account_freeze_is_high():
    # text9: блокировка счетов ФНС
    assert rules.assess(make(CircumstanceType.ACCOUNT_FREEZE)) == RiskLevel.HIGH


def test_rating_action_is_medium():
    # text6: отзыв рейтинга
    assert rules.assess(make(CircumstanceType.RATING_ACTION)) == RiskLevel.MEDIUM


def test_pvo_termination_is_low():
    # text3: расторжение договора с ПВО
    assert rules.assess(make(CircumstanceType.PVO_TERMINATION)) == RiskLevel.LOW


def test_llm_can_raise_but_not_lower():
    # Консервативно: берём max(rules, llm)
    c = make(CircumstanceType.PVO_TERMINATION, llm_risk_level=RiskLevel.HIGH)
    assert rules.assess(c) == RiskLevel.HIGH

    c2 = make(CircumstanceType.TECHNICAL_DEFAULT, llm_risk_level=RiskLevel.LOW)
    assert rules.assess(c2) == RiskLevel.HIGH


def make_nf(
    obligation_type: ObligationType,
    *,
    default_kind: DefaultKind = DefaultKind.TECHNICAL,
    is_partial: bool = False,
    llm_risk_level: RiskLevel = RiskLevel.HIGH,
) -> NonFulfillment:
    """Фабрика NonFulfillment с разумными дефолтами для тестов."""
    return NonFulfillment(
        obligation_type=obligation_type,
        default_kind=default_kind,
        is_partial=is_partial,
        obligation_amount=1000.0,
        unfulfilled_amount=1000.0,
        currency=PaymentCurrency.RUB,
        due_date=None,
        reason="test",
        planned_fulfillment_date=None,
        tech_default_start=None,
        tech_default_end=None,
        llm_risk_level=llm_risk_level,
        llm_risk_rationale="test",
    )


def test_maturity_default_is_critical():
    # text2: дефолт по номиналу
    assert rules.assess_non_fulfillment(make_nf(ObligationType.MATURITY)) == RiskLevel.CRITICAL


def test_full_default_is_critical():
    c = make_nf(ObligationType.COUPON, default_kind=DefaultKind.FULL)
    assert rules.assess_non_fulfillment(c) == RiskLevel.CRITICAL


def test_technical_coupon_is_high():
    # text1/4/5: техдефолт по купону
    assert rules.assess_non_fulfillment(make_nf(ObligationType.COUPON)) == RiskLevel.HIGH


def test_partial_amortization_technical_is_high():
    # text3: частичное погашение, техдефолт
    c = make_nf(ObligationType.PARTIAL_AMORTIZATION, is_partial=True)
    assert rules.assess_non_fulfillment(c) == RiskLevel.HIGH


def test_nf_llm_can_raise_but_not_lower():
    c = make_nf(ObligationType.COUPON, llm_risk_level=RiskLevel.CRITICAL)
    assert rules.assess_non_fulfillment(c) == RiskLevel.CRITICAL
    c2 = make_nf(ObligationType.MATURITY, llm_risk_level=RiskLevel.LOW)
    assert rules.assess_non_fulfillment(c2) == RiskLevel.CRITICAL


def test_meets_threshold():
    assert rules.meets_threshold(RiskLevel.HIGH, RiskLevel.MEDIUM)
    assert rules.meets_threshold(RiskLevel.MEDIUM, RiskLevel.MEDIUM)
    assert not rules.meets_threshold(RiskLevel.LOW, RiskLevel.MEDIUM)
    assert not rules.meets_threshold(RiskLevel.NOISE, RiskLevel.MEDIUM)
