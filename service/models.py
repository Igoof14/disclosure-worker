from __future__ import annotations

import enum
from datetime import date, datetime
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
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
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from service.schemas import PaymentCategory, PaymentCurrency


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
    reporting_period_start: Mapped[date] = mapped_column(
        Date, nullable=False, comment="Начало отчетного периода"
    )
    reporting_period_end: Mapped[date] = mapped_column(
        Date, nullable=False, comment="Конец отчетного периода"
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
    obligation_due_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="Дата исполнения обязательства"
    )
    fulfillment_percent: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Процент исполнения обязательства"
    )
    fulfillment_comment: Mapped[str] = mapped_column(
        Text, nullable=False, comment="Комментарий об исполнении"
    )

    company: Mapped[Company] = relationship(back_populates="payments")
