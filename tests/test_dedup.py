"""Юнит-тесты ключа темы и cooldown'ов. Без БД и без LLM."""

from service.handlers.circumstance_schemas import CircumstanceType
from service.handlers.non_fulfillment_schemas import ObligationType
from service.risk import dedup

INN = "7716851730"


def key(
    *,
    source_type: str = "circumstance",
    company_id: int = 1,
    issuer_inn: str | None = INN,
    signal_type: str | None = CircumstanceType.LITIGATION.value,
    case_number: str | None = None,
    isins: list[str] | None = None,
) -> str:
    """Фабрика ключа с разумными дефолтами для тестов."""
    return dedup.build_key(
        source_type=source_type,
        company_id=company_id,
        issuer_inn=issuer_inn,
        signal_type=signal_type,
        case_number=case_number,
        isins=isins if isins is not None else ["RU000A1"],
    )


# --- терминальные типы схлопываются в один кейс ---


def test_terminal_type_collapses_different_cases():
    # text5 и text11: Эбис, оба про банкротство, разные эпизоды одного дела.
    # Раньше это были два алерта — теперь одна тема.
    text5 = key(
        signal_type=CircumstanceType.BANKRUPTCY_PROCEEDING.value,
        case_number="А40-2509/2023",
        isins=["RU000A1"],
    )
    text11 = key(
        signal_type=CircumstanceType.BANKRUPTCY_PROCEEDING.value,
        case_number="А40-99999/2024",
        isins=["RU000A2"],
    )
    assert text5 == text11


def test_terminal_types_differ_from_each_other():
    proceeding = key(signal_type=CircumstanceType.BANKRUPTCY_PROCEEDING.value)
    default = key(signal_type=CircumstanceType.DEFAULT.value)
    assert proceeding != default


# --- нетерминальные различаются по делу и бумагам ---


def test_different_case_numbers_are_different_topics():
    assert key(case_number="А40-111/2024") != key(case_number="А40-222/2024")


def test_same_case_number_is_one_topic():
    assert key(case_number="А40-111/2024") == key(case_number="А40-111/2024")


def test_case_number_normalized_by_spaces_and_case():
    assert key(case_number="а40-111/2024") == key(case_number=" А40-111 / 2024 ")


def test_missing_case_number_collapses_by_type():
    assert key(case_number=None) == key(case_number="")


def test_isin_order_and_duplicates_do_not_matter():
    assert key(isins=["RU000B", "RU000A", "RU000A"]) == key(isins=["RU000A", "RU000B"])


def test_different_isins_are_different_topics():
    assert key(isins=["RU000A"]) != key(isins=["RU000B"])


def test_signal_type_separates_topics():
    litigation = key(signal_type=CircumstanceType.LITIGATION.value)
    tax = key(signal_type=CircumstanceType.TAX_CLAIM.value)
    assert litigation != tax


# --- эмитент ---


def test_different_issuers_are_different_topics():
    assert key(issuer_inn="7716851730") != key(issuer_inn="7707083893")


def test_missing_inn_falls_back_to_company_id():
    first = key(issuer_inn=None, company_id=1)
    second = key(issuer_inn=None, company_id=2)
    assert first != second
    # И не совпадает с эмитентом, у которого ИНН распознался.
    assert first != key(issuer_inn=INN, company_id=1)


# --- пространства signal_type у разных типов раскрытий не пересекаются ---


def test_source_type_separates_namespaces():
    # "default" — и тип обстоятельства, и source_type неисполнения обязательств.
    circumstance_default = key(
        source_type="circumstance", signal_type=CircumstanceType.DEFAULT.value
    )
    non_fulfillment = key(
        source_type="default", signal_type=ObligationType.COUPON.value
    )
    assert circumstance_default != non_fulfillment


def test_non_fulfillment_same_coupon_is_one_topic():
    first = key(source_type="default", signal_type=ObligationType.COUPON.value)
    second = key(source_type="default", signal_type=ObligationType.COUPON.value)
    assert first == second


def test_non_fulfillment_obligation_types_differ():
    coupon = key(source_type="default", signal_type=ObligationType.COUPON.value)
    maturity = key(source_type="default", signal_type=ObligationType.MATURITY.value)
    assert coupon != maturity


# --- cooldown ---


def test_cooldown_for_known_pairs():
    assert (
        dedup.cooldown_days("circumstance", CircumstanceType.BANKRUPTCY_PROCEEDING.value)
        == 180
    )
    assert (
        dedup.cooldown_days("circumstance", CircumstanceType.TECHNICAL_DEFAULT.value)
        == 30
    )
    assert dedup.cooldown_days("default", ObligationType.MATURITY.value) == 180


def test_cooldown_falls_back_to_default():
    assert dedup.cooldown_days("circumstance", "other") == dedup.DEFAULT_COOLDOWN_DAYS
    assert dedup.cooldown_days("circumstance", None) == dedup.DEFAULT_COOLDOWN_DAYS
    # Пара из чужого пространства не должна подхватить чужой cooldown.
    assert (
        dedup.cooldown_days("default", CircumstanceType.TECHNICAL_DEFAULT.value)
        == dedup.DEFAULT_COOLDOWN_DAYS
    )


def test_key_is_stable_hex_digest():
    value = key()
    assert len(value) == 64
    assert value == key()
