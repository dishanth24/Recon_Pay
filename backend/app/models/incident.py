from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.catalog import utcnow


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        # Safety invariant: at most one incident per agent action.
        Index(
            "uq_incidents_agent_action_id",
            "agent_action_id",
            unique=True,
            sqlite_where=text("agent_action_id IS NOT NULL"),
            postgresql_where=text("agent_action_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    incident_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    agent_action_id: Mapped[int | None] = mapped_column(
        ForeignKey("agent_actions.id"), nullable=True
    )
    complaint_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="complaint_received")
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error_type: Mapped[int | None] = mapped_column(Integer, nullable=True)
    affected_rule_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    erroneous_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("pricing_rules.id"), nullable=True
    )
    correct_rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("pricing_rules.id"), nullable=True
    )
    window_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    matched_candidate_ids_json: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    evidence_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    investigation_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai_cached: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_owed_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_refunded_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, onupdate=utcnow
    )


class RefundPlan(Base):
    __tablename__ = "refund_plans"
    __table_args__ = (
        UniqueConstraint("incident_id", "plan_version", name="uq_refund_plans_incident_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), nullable=False, index=True)
    plan_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="traced")
    plan_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_paid_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_correct_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_previous_refunded_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_refund_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    affected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    excluded_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Audit snapshot
    audit_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    audit_code_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    audit_recomputed_total_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    audit_discrepancies_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    audit_llm_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    audit_llm_challenges_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    audit_llm_cached: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    audited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Approval snapshot
    approved_plan_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_amount_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    approver_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pin_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approval_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class RefundPlanLine(Base):
    __tablename__ = "refund_plan_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("refund_plans.id"), nullable=False, index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    order_item_id: Mapped[int | None] = mapped_column(ForeignKey("order_items.id"), nullable=True)
    order_payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("order_payments.id"), nullable=True
    )
    dedup_key: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False)
    disposition: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    reason_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    paid_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    correct_total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    previous_refunded_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    refundable_balance_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    calculated_refund_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    breakdown_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class RefundPayout(Base):
    __tablename__ = "refund_payouts"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_refund_payouts_amount_positive"),
        # Rule 14: executor payouts MUST carry a non-null agent_action_id.
        CheckConstraint(
            "source != 'reconpay_executor' OR agent_action_id IS NOT NULL",
            name="ck_refund_payouts_executor_requires_action",
        ),
        # Cross-incident safety: never refund the same mistake twice even across incidents.
        Index(
            "uq_refund_payouts_action_dedup",
            "agent_action_id",
            "dedup_key",
            unique=True,
            sqlite_where=text(
                "agent_action_id IS NOT NULL AND source = 'reconpay_executor'"
            ),
            postgresql_where=text(
                "agent_action_id IS NOT NULL AND source = 'reconpay_executor'"
            ),
        ),
        # Per-incident idempotency across line-, order-, and payment-level errors.
        Index(
            "uq_refund_payouts_incident_dedup",
            "incident_id",
            "dedup_key",
            unique=True,
            sqlite_where=text("incident_id IS NOT NULL"),
            postgresql_where=text("incident_id IS NOT NULL"),
        ),
        # Line-level idempotency directly matching AGENTS.md.
        Index(
            "uq_refund_payouts_incident_order_item",
            "incident_id",
            "order_item_id",
            unique=True,
            sqlite_where=text("incident_id IS NOT NULL AND order_item_id IS NOT NULL"),
            postgresql_where=text("incident_id IS NOT NULL AND order_item_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("domain_packs.id"), nullable=False, index=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id"), nullable=True)
    agent_action_id: Mapped[int | None] = mapped_column(
        ForeignKey("agent_actions.id"), nullable=True
    )
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("refund_plans.id"), nullable=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    order_item_id: Mapped[int | None] = mapped_column(ForeignKey("order_items.id"), nullable=True)
    order_payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("order_payments.id"), nullable=True
    )
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False, index=True)
    dedup_key: Mapped[str] = mapped_column(String(120), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    applies_to_error: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
