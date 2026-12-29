from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    """UTC naive timestamp for consistent SQLite + Postgres storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.isoformat() + "Z"


class DomainPack(Base):
    __tablename__ = "domain_packs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (UniqueConstraint("pack_id", "code", name="uq_items_pack_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class WorkTicket(Base):
    __tablename__ = "work_tickets"
    __table_args__ = (
        UniqueConstraint("pack_id", "ticket_code", name="uq_tickets_pack_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    ticket_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    target_rule_type: Mapped[str] = mapped_column(String(32), nullable=False, default="unit_price")
    target_item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"), nullable=True)
    target_rule_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approved_params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="manager")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class PricingRule(Base):
    __tablename__ = "pricing_rules"
    __table_args__ = (
        UniqueConstraint("pack_id", "rule_key", "version", name="uq_rules_pack_key_version"),
        Index("ix_rules_pack_key_effective", "pack_id", "rule_key", "effective_from"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    rule_key: Mapped[str] = mapped_column(String(120), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"), nullable=True, index=True)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("work_tickets.id"), nullable=True)
    agent_action_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "agent_actions.id",
            use_alter=True,
            name="fk_pricing_rules_agent_action_id",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class AgentAction(Base):
    __tablename__ = "agent_actions"
    __table_args__ = (
        UniqueConstraint("pack_id", "action_code", name="uq_actions_pack_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    action_code: Mapped[str] = mapped_column(String(64), nullable=False)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("work_tickets.id"), nullable=True)
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False, default="ShopAgent-v1")
    action_type: Mapped[str] = mapped_column(String(32), nullable=False, default="update_rule")
    claimed_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    before_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "pricing_rules.id",
            use_alter=True,
            name="fk_agent_actions_before_rule_id",
        ),
        nullable=True,
    )
    after_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "pricing_rules.id",
            use_alter=True,
            name="fk_agent_actions_after_rule_id",
        ),
        nullable=True,
    )
    before_params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    after_params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    acted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    reverted_by_action_id: Mapped[int | None] = mapped_column(
        ForeignKey("agent_actions.id"), nullable=True
    )
