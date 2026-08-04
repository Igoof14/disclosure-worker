from __future__ import annotations

import enum
from datetime import date, datetime
from typing import ClassVar

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from service.common.schemas import PaymentCategory, PaymentCurrency, RiskLevel


class Base(DeclarativeBase):
    """Базовый класс для всех моделей."""

    metadata: ClassVar[MetaData] = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )  #


class Company(Base):
    """Модель компании-эмитента."""

    __tablename__: str = "disclosure_companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(
        String(500), nullable=False, comment="Полное наименование"
    )
    address: Mapped[str | None] = mapped_column(String(500), nullable=True, comment="Адрес")
    ogrn: Mapped[str | None] = mapped_column(String(15), nullable=True, comment="ОГРН")
    inn: Mapped[str | None] = mapped_column(String(12), nullable=True, comment="ИНН")
    issuer_code: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Уникальный код эмитента",
    )
    disclosure_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="URL для раскрытия информации",
    )

    payments: Mapped[list[Payment]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_company_inn", "inn"),
        UniqueConstraint("inn", name="uq_company_inn"),
    )


class Payment(Base):
    """Модель выплаты по ценной бумаге."""

    __tablename__: str = "disclosure_payments"

    id: Mapped[int] = mapped_column(primary_key=True)

    company_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("disclosure_companies.id", ondelete="CASCADE"),
        nullable=False,
        comment="Ссылка на эмитента",
    )

    # --- источник (событие ленты раскрытий) ---
    event_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="id события в ленте раскрытий"
    )
    event_url: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Ссылка на раскрытие в ленте"
    )

    # --- issuer (часть данных эмитента на момент конкретного события) ---
    inn: Mapped[str | None] = mapped_column(String(50), nullable=True, comment="ИНН")
    event_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="Дата события раскрытия"
    )

    # --- securities ---
    registration_number: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="Регистрационный номер выпуска"
    )
    registration_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="Дата регистрации выпуска"
    )
    isin: Mapped[str | None] = mapped_column(String(12), nullable=True, comment="ISIN")
    cfi_code: Mapped[str | None] = mapped_column(String(6), nullable=True, comment="CFI код")

    # --- payment category ---
    payment_category: Mapped[PaymentCategory] = mapped_column(
        Enum(
            PaymentCategory,
            name="payment_category_enum",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        comment="Вид выплаты",
    )

    # --- reporting period ---
    reporting_period_label: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Название отчетного периода"
    )
    reporting_period_start: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="Начало отчетного периода"
    )
    reporting_period_end: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="Конец отчетного периода"
    )

    # --- totals ---
    total_payment_amount: Mapped[float] = mapped_column(
        Float, nullable=False, comment="Общая сумма выплаты"
    )
    total_amount_currency: Mapped[PaymentCurrency] = mapped_column(
        Enum(
            PaymentCurrency,
            name="payment_currency_enum",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        comment="Валюта общей суммы",
    )
    total_securities_count: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Количество ценных бумаг"
    )

    # --- payment per security ---
    payment_per_security_value: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Размер выплаты на одну бумагу"
    )
    payment_per_security_currency: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Валюта выплаты на одну бумагу"
    )

    # --- obligation / fulfillment ---
    obligation_due_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="Дата исполнения обязательства"
    )
    fulfillment_percent: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Процент исполнения обязательства"
    )
    fulfillment_comment: Mapped[str] = mapped_column(
        Text, nullable=False, comment="Комментарий об исполнении"
    )

    company: Mapped[Company] = relationship(back_populates="payments")


class RiskSignal(Base):
    """Нормализованный риск-сигнал (единая точка для всех типов раскрытий)."""

    # Индекс и констрейнт ниже названы по старому имени таблицы: RENAME в Postgres
    # их не переименовывает, модель должна совпадать с фактической базой.
    __tablename__: str = "disclosure_risk_signals"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("disclosure_companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    issuer_inn: Mapped[str | None] = mapped_column(String(12), nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(50), nullable=False, comment="Тип раскрытия-источника"
    )
    source_message_id: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="message_id раскрытия (ключ идемпотентности)"
    )
    risk_level: Mapped[RiskLevel] = mapped_column(
        Enum(
            RiskLevel,
            name="risk_level_enum",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    circumstance_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    detail_table: Mapped[str] = mapped_column(String(100), nullable=False)
    detail_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_risk_signal_inn", "issuer_inn"),
        UniqueConstraint("source_message_id", name="uq_risk_signal_source_message_id"),
    )


class DisclosureCircumstance(Base):
    """Detail-таблица обстоятельств. Пишется всегда, в т.ч. для NOISE."""

    __tablename__: str = "disclosure_circumstances"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("disclosure_companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_message_id: Mapped[str] = mapped_column(String(255), nullable=False)
    event_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="id события в ленте раскрытий"
    )
    event_url: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Ссылка на раскрытие в ленте"
    )
    isins: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)

    circumstance_type: Mapped[str] = mapped_column(String(50), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    initiator: Mapped[str] = mapped_column(String(50), nullable=False)
    concerns_issuer_directly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    circumstance_resolved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_monetary_default: Mapped[bool] = mapped_column(Boolean, nullable=False)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    court_case_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    llm_risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    llm_risk_rationale: Mapped[str] = mapped_column(Text, nullable=False)
    final_risk_level: Mapped[str] = mapped_column(String(20), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("idx_circumstance_message_id", "source_message_id"),)


class DisclosureDefault(Base):
    """Detail-таблица неисполнения обязательств. Всегда ≥ HIGH."""

    __tablename__: str = "disclosure_defaults"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("disclosure_companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_message_id: Mapped[str] = mapped_column(String(255), nullable=False)
    event_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="id события в ленте раскрытий"
    )
    event_url: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Ссылка на раскрытие в ленте"
    )
    isins: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)

    obligation_type: Mapped[str] = mapped_column(String(30), nullable=False)
    default_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    is_partial: Mapped[bool] = mapped_column(Boolean, nullable=False)
    obligation_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    unfulfilled_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    planned_fulfillment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    tech_default_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    tech_default_end: Mapped[date | None] = mapped_column(Date, nullable=True)

    llm_risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    llm_risk_rationale: Mapped[str] = mapped_column(Text, nullable=False)
    final_risk_level: Mapped[str] = mapped_column(String(20), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("idx_default_message_id", "source_message_id"),)


class AlertDedupState(Base):
    """Состояние темы алерта: гасит повторные раскрытия об одном обстоятельстве.

    Одна строка на тему (ключ считает `risk/dedup.py`), а не запрос по истории
    сигналов: решение «алертить или молчать» — атомарный upsert по `dedup_key`,
    поэтому параллельные воркеры не пробьют подавление.
    """

    __tablename__: str = "alert_dedup_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    dedup_key: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="sha256 темы (см. risk/dedup.build_key)"
    )

    # Ранг, а не enum: сравнение на эскалацию происходит в SQL внутри
    # ON CONFLICT ... WHERE, а порядок нативного enum'а Postgres не совпадает
    # со шкалой RISK_ORDER.
    last_risk_rank: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="RISK_ORDER последнего разосланного алерта"
    )
    last_alerted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_alert_key: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="message_id последнего разосланного алерта"
    )

    # --- наблюдаемость: «почему не пришло» иначе не отладить ---
    issuer_inn: Mapped[str | None] = mapped_column(String(12), nullable=True)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    signal_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    seen_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    suppressed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        Index("idx_alert_dedup_inn", "issuer_inn"),
        UniqueConstraint("dedup_key", name="uq_alert_dedup_state_dedup_key"),
    )


class NotificationStatus(enum.Enum):
    """Статус задачи на рассылку."""

    PENDING = "pending"
    ENQUEUED = "enqueued"
    DONE = "done"
    FAILED = "failed"


class NotificationOutbox(Base):
    """Леджер уведомлений (outbox). Гарантирует «один алерт — один раз»."""

    __tablename__: str = "notification_outbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_key: Mapped[str] = mapped_column(String(255), nullable=False)
    risk_signal_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("disclosure_risk_signals.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(
            NotificationStatus,
            name="notification_status_enum",
            native_enum=True,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=NotificationStatus.PENDING,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    enqueued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("alert_key", name="uq_notification_outbox_alert_key"),
    )
