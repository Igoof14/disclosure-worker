"""Content-дедупликация алертов: что считать «той же новостью».

Дедуп по `message_id` (`disclosure_risk_signals.source_message_id`) ловит только ретраи и
повторную доставку одного сообщения. Но ПВО публикует новое раскрытие о том же
тянущемся обстоятельстве каждый месяц — новый message_id, новый сигнал, новый
алерт. Здесь считается ключ темы: повторы по нему подавляются, пока не вырос
уровень риска либо не истёк cooldown.

Логика чистая (без БД) — тюнится и покрывается тестами так же, как `rules.py`.
"""

from __future__ import annotations

import hashlib

from service.handlers.circumstance_schemas import CircumstanceType
from service.handlers.non_fulfillment_schemas import ObligationType
from service.risk.rules import TERMINAL_TYPES

# Типы, для которых ключ строится грубо — без номера дела и ISIN. Банкротство
# эмитента одно, а инкрементальных сообщений по нему десятки (мелкие иски,
# оспаривание сделок): всё это один кейс, а не поток независимых новостей.
TERMINAL_KEY_TYPES: set[str] = {t.value for t in TERMINAL_TYPES}

# Через сколько дней тема снова считается свежей и алертит повторно.
#
# Ключ — пара (source_type, signal_type): у circumstance в signal_type едет
# CircumstanceType, у non_fulfillment — ObligationType, и значения пересекаются
# по смыслу, но не по пространству ("default" — тип обстоятельства и он же
# source_type неисполнения).
COOLDOWN_DAYS: dict[tuple[str, str], int] = {
    # --- circumstance: тянущиеся процедуры напоминают о себе редко ---
    ("circumstance", CircumstanceType.BANKRUPTCY_PROCEEDING.value): 180,
    ("circumstance", CircumstanceType.DEFAULT.value): 180,
    ("circumstance", CircumstanceType.BANKRUPTCY_FILING.value): 180,
    # Техдефолт живёт до конца cure-периода — либо вылечится, либо станет
    # полным дефолтом (а это уже эскалация, она пробьёт подавление сама).
    ("circumstance", CircumstanceType.TECHNICAL_DEFAULT.value): 30,
    ("circumstance", CircumstanceType.LITIGATION.value): 90,
    ("circumstance", CircumstanceType.TAX_CLAIM.value): 90,
    ("circumstance", CircumstanceType.ASSET_SEIZURE.value): 90,
    ("circumstance", CircumstanceType.ACCOUNT_FREEZE.value): 90,
    ("circumstance", CircumstanceType.COVENANT_BREACH.value): 90,
    ("circumstance", CircumstanceType.RATING_ACTION.value): 90,
    ("circumstance", CircumstanceType.RESTRUCTURING.value): 90,
    ("circumstance", CircumstanceType.PVO_TERMINATION.value): 180,
    # --- non_fulfillment: source_type = "default", signal_type = ObligationType ---
    ("default", ObligationType.MATURITY.value): 180,
    ("default", ObligationType.COUPON.value): 90,
    ("default", ObligationType.PARTIAL_AMORTIZATION.value): 90,
}

DEFAULT_COOLDOWN_DAYS = 90


def cooldown_days(source_type: str, signal_type: str | None) -> int:
    """Сколько дней подавлять повтор темы того же уровня риска."""
    if signal_type is None:
        return DEFAULT_COOLDOWN_DAYS
    return COOLDOWN_DAYS.get((source_type, signal_type), DEFAULT_COOLDOWN_DAYS)


def build_key(
    *,
    source_type: str,
    company_id: int,
    issuer_inn: str | None,
    signal_type: str | None,
    case_number: str | None,
    isins: list[str],
) -> str:
    """Считает ключ темы алерта.

    Терминальные типы схлопываются до «эмитент + тип»: все сообщения о
    банкротстве одного эмитента — один кейс. Остальные различаются ещё и по
    номеру дела и набору бумаг, поэтому два разных иска алертят раздельно.
    """
    # ИНН может не распознаться — тогда эмитента различаем по строке в БД,
    # иначе ключи разных компаний без ИНН схлопнулись бы в один.
    issuer = issuer_inn or f"cid:{company_id}"
    parts = [issuer, source_type, signal_type or ""]

    if signal_type not in TERMINAL_KEY_TYPES:
        parts.append(_normalize_case_number(case_number))
        # Порядок и дубликаты ISIN приходят от LLM как попало.
        parts.append(",".join(sorted(set(isins))))

    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _normalize_case_number(case_number: str | None) -> str:
    """Приводит номер дела к сравнимому виду (регистр и пробелы плавают)."""
    if not case_number:
        return ""
    return "".join(case_number.split()).upper()
