from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.catalog import utcnow


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    public_token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    customer_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    wallet_balance_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("pack_id", "order_number", name="uq_orders_pack_number"),
        CheckConstraint("paid_paise >= 0", name="ck_orders_paid_nonneg"),
        CheckConstraint("total_charged_paise >= 0", name="ck_orders_total_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    order_number: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    payment_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    coupon_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    saved_cart_jti: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    pricing_snapshot_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    placed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    subtotal_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    fee_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tax_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_charged_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    paid_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fees_are_taxed_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    adjustments_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    applied_rules_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity_milli > 0", name="ck_order_items_qty_positive"),
        CheckConstraint("unit_price_paise >= 0", name="ck_order_items_price_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False, index=True)
    item_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    unit_snapshot: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity_milli: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_subtotal_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_discount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    applied_price_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("pricing_rules.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class OrderPayment(Base):
    __tablename__ = "order_payments"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_order_payments_amount_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    payment_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    payment_purpose: Mapped[str] = mapped_column(String(64), nullable=False, default="order_settlement")
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="captured")
    paid_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
