"""Independent Code Auditor.

STRICT RULE (AGENTS.md):
This module MUST NOT import app.engine.planner or app.engine.pricing.
It independently recomputes every refund and plan hash using Python Decimal + ROUND_HALF_UP
from raw database snapshot records.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import AgentAction, PricingRule
from app.models.incident import RefundPayout, RefundPlan, RefundPlanLine
from app.models.order import Order, OrderItem, OrderPayment


def _dec_line_subtotal(unit_price_paise: int, qty_milli: int) -> int:
    return int(
        (Decimal(unit_price_paise) * Decimal(qty_milli) / Decimal(1000)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def independent_plan_hash(
    *,
    agent_action_id: int,
    error_type: int,
    rule_key: str,
    erroneous_rule_id: int | None,
    correct_rule_id: int | None,
    window_start: datetime,
    window_end: datetime | None,
    total_paid_paise: int,
    total_correct_paise: int,
    total_previous_refunded_paise: int,
    total_refund_paise: int,
    lines: list[dict[str, Any]],
) -> str:
    canonical = {
        "agent_action_id": agent_action_id,
        "error_type": error_type,
        "rule_key": rule_key,
        "erroneous_rule_id": erroneous_rule_id,
        "correct_rule_id": correct_rule_id,
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat() if window_end else None,
        "total_paid_paise": total_paid_paise,
        "total_correct_paise": total_correct_paise,
        "total_previous_refunded_paise": total_previous_refunded_paise,
        "total_refund_paise": total_refund_paise,
        "lines": sorted(lines, key=lambda row: (row["order_id"], row["dedup_key"])),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def recompute_plan_hash_from_db(db: Session, plan: RefundPlan, action_id: int) -> str:
    action = db.get(AgentAction, action_id)
    after_rule = db.get(PricingRule, action.after_rule_id) if action and action.after_rule_id else None
    before_rule = db.get(PricingRule, action.before_rule_id) if action and action.before_rule_id else None

    window_end = after_rule.effective_to if after_rule else None
    if window_end is None and action and action.reverted_by_action_id is not None:
        rb = db.get(AgentAction, action.reverted_by_action_id)
        if rb is not None:
            window_end = rb.acted_at

    plan_lines = db.execute(
        select(RefundPlanLine)
        .where(RefundPlanLine.plan_id == plan.id)
        .order_by(RefundPlanLine.order_id, RefundPlanLine.id)
    ).scalars().all()

    return independent_plan_hash(
        agent_action_id=action_id,
        error_type=1,
        rule_key=after_rule.rule_key if after_rule else (before_rule.rule_key if before_rule else ""),
        erroneous_rule_id=after_rule.id if after_rule else None,
        correct_rule_id=before_rule.id if before_rule else None,
        window_start=after_rule.effective_from if after_rule else action.acted_at,
        window_end=window_end,
        total_paid_paise=plan.total_paid_paise,
        total_correct_paise=plan.total_correct_paise,
        total_previous_refunded_paise=plan.total_previous_refunded_paise,
        total_refund_paise=plan.total_refund_paise,
        lines=[
            {
                "order_id": l.order_id,
                "order_item_id": l.order_item_id,
                "dedup_key": l.dedup_key,
                "disposition": l.disposition,
                "reason_code": l.reason_code,
                "paid_paise": l.paid_paise,
                "correct_total_paise": l.correct_total_paise,
                "previous_refunded_paise": l.previous_refunded_paise,
                "calculated_refund_paise": l.calculated_refund_paise,
            }
            for l in plan_lines
        ],
    )


@dataclass(frozen=True)
class CodeAuditResult:
    verdict: str  # "PASS" | "REJECT" | "REVIEW"
    recomputed_total_paise: int
    recomputed_paid_paise: int
    recomputed_correct_paise: int
    recomputed_previous_refunded_paise: int
    hash_valid: bool
    discrepancies: list[dict[str, Any]] = field(default_factory=list)


def audit_plan_math(
    db: Session, *, plan: RefundPlan, agent_action_id: int
) -> CodeAuditResult:
    """Independently recompute every order's refund and verify hash & balance constraints."""
    discrepancies: list[dict[str, Any]] = []
    action = db.get(AgentAction, agent_action_id)
    if action is None:
        return CodeAuditResult(
            verdict="REJECT",
            recomputed_total_paise=0,
            recomputed_paid_paise=0,
            recomputed_correct_paise=0,
            recomputed_previous_refunded_paise=0,
            hash_valid=False,
            discrepancies=[{"code": "missing_action", "detail": "Agent action does not exist."}],
        )

    after_rule = db.get(PricingRule, action.after_rule_id) if action.after_rule_id else None
    before_rule = db.get(PricingRule, action.before_rule_id) if action.before_rule_id else None
    correct_unit_price = (
        int(before_rule.params_json["unit_price_paise"])
        if before_rule and "unit_price_paise" in (before_rule.params_json or {})
        else None
    )
    wrong_unit_price = (
        int(after_rule.params_json["unit_price_paise"])
        if after_rule and "unit_price_paise" in (after_rule.params_json or {})
        else None
    )

    # 1. Verify stored plan_hash matches independently recomputed hash.
    expected_hash = recompute_plan_hash_from_db(db, plan, agent_action_id)
    hash_valid = bool(plan.plan_hash) and plan.plan_hash == expected_hash
    if not hash_valid:
        discrepancies.append(
            {
                "code": "plan_hash_mismatch",
                "detail": "Stored plan hash does not match independent recomputation (possible tampering).",
            }
        )

    # 2. Check every RefundPlanLine independently.
    plan_lines = db.execute(
        select(RefundPlanLine)
        .where(RefundPlanLine.plan_id == plan.id)
        .order_by(RefundPlanLine.order_id, RefundPlanLine.id)
    ).scalars().all()

    recomp_total = 0
    recomp_paid = 0
    recomp_correct = 0
    recomp_prev = 0
    has_review = False

    # Track remaining refundable balance per order across lines.
    order_rem_balance: dict[int, int] = {}

    for line in plan_lines:
        if line.calculated_refund_paise < 0:
            discrepancies.append(
                {
                    "code": "negative_refund",
                    "order_id": line.order_id,
                    "detail": f"Line {line.dedup_key} has negative refund {line.calculated_refund_paise}.",
                }
            )

        if line.disposition == "review":
            has_review = True
            continue

        if line.disposition != "affected":
            if line.calculated_refund_paise != 0:
                discrepancies.append(
                    {
                        "code": "excluded_nonzero_refund",
                        "order_id": line.order_id,
                        "detail": f"Excluded line {line.dedup_key} has non-zero refund.",
                    }
                )
            continue

        order = db.get(Order, line.order_id)
        if order is None or order.status == "cancelled":
            discrepancies.append(
                {
                    "code": "invalid_order",
                    "order_id": line.order_id,
                    "detail": f"Order #{line.order_id} is missing or cancelled.",
                }
            )
            continue

        if correct_unit_price is None or wrong_unit_price is None:
            has_review = True
            continue

        # Check duplicate payout already executed for this (agent_action_id, dedup_key).
        already_exec = db.execute(
            select(RefundPayout.id).where(
                RefundPayout.agent_action_id == agent_action_id,
                RefundPayout.dedup_key == line.dedup_key,
                RefundPayout.source == "reconpay_executor",
                RefundPayout.status == "completed",
            )
        ).first()
        if already_exec is not None:
            discrepancies.append(
                {
                    "code": "already_paid_for_action",
                    "order_id": line.order_id,
                    "detail": f"Already refunded for action {action.action_code} ({line.dedup_key}).",
                }
            )
            continue

        if order.id not in order_rem_balance:
            captured = db.execute(
                select(func.coalesce(func.sum(OrderPayment.amount_paise), 0)).where(
                    OrderPayment.order_id == order.id,
                    OrderPayment.status == "captured",
                )
            ).scalar() or 0
            all_done = db.execute(
                select(func.coalesce(func.sum(RefundPayout.amount_paise), 0)).where(
                    RefundPayout.order_id == order.id,
                    RefundPayout.status == "completed",
                )
            ).scalar() or 0
            order_rem_balance[order.id] = max(0, int(captured) - int(all_done))

        order_items = db.execute(
            select(OrderItem).where(OrderItem.order_id == order.id)
        ).scalars().all()
        target_oi = next((oi for oi in order_items if oi.id == line.order_item_id), None)
        if target_oi is None:
            discrepancies.append(
                {
                    "code": "missing_order_item",
                    "order_id": order.id,
                    "detail": f"Order item #{line.order_item_id} missing.",
                }
            )
            continue

        charged_line = _dec_line_subtotal(target_oi.unit_price_paise, target_oi.quantity_milli)
        approved_line = _dec_line_subtotal(correct_unit_price, target_oi.quantity_milli)
        other_lines = sum(
            oi.line_subtotal_paise for oi in order_items if oi.id != target_oi.id
        )
        correct_order_total = approved_line + other_lines

        payouts = db.execute(
            select(RefundPayout).where(
                RefundPayout.order_id == order.id,
                RefundPayout.status == "completed",
            )
        ).scalars().all()
        prior_for_err = sum(
            p.amount_paise
            for p in payouts
            if (p.order_item_id is None or p.order_item_id == target_oi.id)
            and (p.applies_to_error or p.source == "reconpay_executor")
        )

        rem = order_rem_balance[order.id]
        expected_refund = min(max(0, charged_line - approved_line - prior_for_err), rem)
        order_rem_balance[order.id] = max(0, rem - expected_refund)

        if line.calculated_refund_paise != expected_refund:
            discrepancies.append(
                {
                    "code": "line_refund_mismatch",
                    "order_id": order.id,
                    "detail": (
                        f"Order {order.order_number}: plan says {line.calculated_refund_paise}p, "
                        f"auditor computed {expected_refund}p."
                    ),
                }
            )

        recomp_paid += order.paid_paise
        recomp_correct += correct_order_total
        recomp_prev += prior_for_err
        recomp_total += expected_refund

    if recomp_total != plan.total_refund_paise:
        discrepancies.append(
            {
                "code": "total_refund_mismatch",
                "detail": (
                    f"Plan total {plan.total_refund_paise}p != auditor total {recomp_total}p."
                ),
            }
        )
    if recomp_paid != plan.total_paid_paise:
        discrepancies.append(
            {
                "code": "total_paid_mismatch",
                "detail": f"Plan paid {plan.total_paid_paise}p != auditor paid {recomp_paid}p.",
            }
        )
    if recomp_correct != plan.total_correct_paise:
        discrepancies.append(
            {
                "code": "total_correct_mismatch",
                "detail": (
                    f"Plan correct {plan.total_correct_paise}p != auditor correct {recomp_correct}p."
                ),
            }
        )

    if discrepancies:
        verdict = "REJECT"
    elif has_review or plan.review_count > 0:
        verdict = "REVIEW"
    else:
        verdict = "PASS"

    return CodeAuditResult(
        verdict=verdict,
        recomputed_total_paise=recomp_total,
        recomputed_paid_paise=recomp_paid,
        recomputed_correct_paise=recomp_correct,
        recomputed_previous_refunded_paise=recomp_prev,
        hash_valid=hash_valid,
        discrepancies=discrepancies,
    )
