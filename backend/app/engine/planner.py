"""Pure deterministic Planner (no DB, no AI, no hardcoded domain/product strings)."""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from app.engine.money import format_paise_inr, line_subtotal_paise
from app.engine.pricing import reprice_order
from app.engine.tracer import ErrorWindow, OrderItemSnapshot, OrderSnapshot, TraceEntry


@dataclass(frozen=True)
class PlannedLine:
    order_id: int
    order_number: str
    order_item_id: int | None
    dedup_key: str
    customer_id: int
    disposition: str  # "affected" | "excluded" | "review"
    reason_code: str
    reason_text: str
    paid_paise: int
    correct_total_paise: int
    previous_refunded_paise: int
    refundable_balance_paise: int
    calculated_refund_paise: int
    breakdown: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class RefundPlanResult:
    agent_action_id: int
    total_paid_paise: int
    total_correct_paise: int
    total_previous_refunded_paise: int
    total_refund_paise: int
    affected_count: int
    excluded_count: int
    review_count: int
    plan_hash: str
    lines: list[PlannedLine]


def compute_plan_hash(
    *,
    window: ErrorWindow,
    total_paid_paise: int,
    total_correct_paise: int,
    total_previous_refunded_paise: int,
    total_refund_paise: int,
    lines: list[PlannedLine],
) -> str:
    canonical = {
        "agent_action_id": window.agent_action_id,
        "error_type": window.error_type,
        "rule_key": window.rule_key,
        "erroneous_rule_id": window.erroneous_rule_id,
        "correct_rule_id": window.correct_rule_id,
        "window_start": window.window_start.isoformat(),
        "window_end": window.window_end.isoformat() if window.window_end else None,
        "total_paid_paise": total_paid_paise,
        "total_correct_paise": total_correct_paise,
        "total_previous_refunded_paise": total_previous_refunded_paise,
        "total_refund_paise": total_refund_paise,
        "lines": sorted(
            [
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
                for l in lines
            ],
            key=lambda row: (row["order_id"], row["dedup_key"]),
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _item_by_id(order: OrderSnapshot, order_item_id: int | None) -> OrderItemSnapshot | None:
    if order_item_id is None:
        return None
    for item in order.items:
        if item.order_item_id == order_item_id:
            return item
    return None


def build_refund_plan(
    window: ErrorWindow,
    orders: list[OrderSnapshot],
    trace_entries: list[TraceEntry],
) -> RefundPlanResult:
    orders_by_id = {o.order_id: o for o in orders}
    remaining_balance_by_order: dict[int, int] = {}
    for order in orders:
        all_refunded = sum(p.amount_paise for p in order.payouts if p.status == "completed")
        remaining_balance_by_order[order.order_id] = max(0, order.captured_paise - all_refunded)

    planned: list[PlannedLine] = []

    for entry in sorted(trace_entries, key=lambda t: (t.order_id, t.dedup_key)):
        order = orders_by_id[entry.order_id]
        rem_balance = remaining_balance_by_order[order.order_id]

        if entry.disposition != "affected":
            planned.append(
                PlannedLine(
                    order_id=order.order_id,
                    order_number=order.order_number,
                    order_item_id=entry.order_item_id,
                    dedup_key=entry.dedup_key,
                    customer_id=order.customer_id,
                    disposition=entry.disposition,
                    reason_code=entry.reason_code,
                    reason_text=entry.reason_text,
                    paid_paise=order.paid_paise,
                    correct_total_paise=order.paid_paise,
                    previous_refunded_paise=0,
                    refundable_balance_paise=rem_balance,
                    calculated_refund_paise=0,
                    breakdown=[
                        {
                            "label": "Outcome",
                            "amount_paise": 0,
                            "detail": entry.reason_text,
                        }
                    ],
                )
            )
            continue

        item = _item_by_id(order, entry.order_item_id)
        if item is None or window.correct_unit_price_paise is None:
            planned.append(
                PlannedLine(
                    order_id=order.order_id,
                    order_number=order.order_number,
                    order_item_id=entry.order_item_id,
                    dedup_key=entry.dedup_key,
                    customer_id=order.customer_id,
                    disposition="review",
                    reason_code="missing_rule_data",
                    reason_text="Missing item or approved price rule data.",
                    paid_paise=order.paid_paise,
                    correct_total_paise=order.paid_paise,
                    previous_refunded_paise=0,
                    refundable_balance_paise=rem_balance,
                    calculated_refund_paise=0,
                    breakdown=[
                        {
                            "label": "Needs review",
                            "amount_paise": 0,
                            "detail": "Missing item or approved price rule data.",
                        }
                    ],
                )
            )
            continue

        # Whole-order repricing: replace only the affected line under approved rule price.
        repriced_line_subtotals: list[int] = []
        correct_target_line = line_subtotal_paise(
            window.correct_unit_price_paise, item.quantity_milli
        )
        for line_item in order.items:
            if line_item.order_item_id == item.order_item_id:
                repriced_line_subtotals.append(correct_target_line)
            else:
                repriced_line_subtotals.append(line_item.line_subtotal_paise)

        repriced = reprice_order(
            line_subtotals_paise=repriced_line_subtotals,
            discount_steps=[],
            fee_steps=[],
            tax_rate_bps=0,
            fees_are_taxed=order.fees_are_taxed,
        )
        correct_total_paise = repriced["total_paise"]

        prior_for_error = sum(
            p.amount_paise
            for p in order.payouts
            if p.status == "completed"
            and (p.order_item_id is None or p.order_item_id == item.order_item_id)
            and (p.applies_to_error or p.source == "reconpay_executor")
        )

        # Compute line overcharge using repriced difference so whole-order math is exact.
        gross_overcharge = max(0, item.line_subtotal_paise - correct_target_line)
        after_prior = max(0, gross_overcharge - prior_for_error)
        refund_paise = min(after_prior, rem_balance)

        breakdown: list[dict[str, Any]] = [
            {
                "label": f"Charged ({item.item_name})",
                "amount_paise": item.line_subtotal_paise,
                "detail": (
                    f"{item.quantity_milli / 1000:g} {item.unit} × "
                    f"{format_paise_inr(item.unit_price_paise)}"
                ),
            },
            {
                "label": f"Approved price ({item.item_name})",
                "amount_paise": correct_target_line,
                "detail": (
                    f"{item.quantity_milli / 1000:g} {item.unit} × "
                    f"{format_paise_inr(window.correct_unit_price_paise)}"
                ),
            },
            {
                "label": "Gross overcharge",
                "amount_paise": gross_overcharge,
                "detail": f"{format_paise_inr(item.line_subtotal_paise)} − {format_paise_inr(correct_target_line)}",
            },
        ]
        if prior_for_error > 0:
            breakdown.append(
                {
                    "label": "Minus earlier refund(s) for this error",
                    "amount_paise": -prior_for_error,
                    "detail": "Prevents refunding the same overcharge twice.",
                }
            )
        if after_prior > rem_balance:
            breakdown.append(
                {
                    "label": "Capped at refundable balance",
                    "amount_paise": refund_paise,
                    "detail": f"Only {format_paise_inr(rem_balance)} remains refundable on this order.",
                }
            )
        breakdown.append(
            {
                "label": "Refund owed",
                "amount_paise": refund_paise,
                "detail": (
                    f"Order total repriced: {format_paise_inr(order.paid_paise)} → "
                    f"{format_paise_inr(correct_total_paise)}"
                ),
            }
        )

        if refund_paise == 0:
            planned.append(
                PlannedLine(
                    order_id=order.order_id,
                    order_number=order.order_number,
                    order_item_id=item.order_item_id,
                    dedup_key=entry.dedup_key,
                    customer_id=order.customer_id,
                    disposition="excluded",
                    reason_code="already_refunded",
                    reason_text="No refund remaining after earlier refunds or balance cap.",
                    paid_paise=order.paid_paise,
                    correct_total_paise=correct_total_paise,
                    previous_refunded_paise=prior_for_error,
                    refundable_balance_paise=rem_balance,
                    calculated_refund_paise=0,
                    breakdown=breakdown,
                )
            )
        else:
            remaining_balance_by_order[order.order_id] = rem_balance - refund_paise
            planned.append(
                PlannedLine(
                    order_id=order.order_id,
                    order_number=order.order_number,
                    order_item_id=item.order_item_id,
                    dedup_key=entry.dedup_key,
                    customer_id=order.customer_id,
                    disposition="affected",
                    reason_code=entry.reason_code,
                    reason_text=entry.reason_text,
                    paid_paise=order.paid_paise,
                    correct_total_paise=correct_total_paise,
                    previous_refunded_paise=prior_for_error,
                    refundable_balance_paise=rem_balance,
                    calculated_refund_paise=refund_paise,
                    breakdown=breakdown,
                )
            )

    affected_count = sum(1 for l in planned if l.disposition == "affected")
    excluded_count = sum(1 for l in planned if l.disposition == "excluded")
    review_count = sum(1 for l in planned if l.disposition == "review")

    total_paid = sum(l.paid_paise for l in planned if l.disposition == "affected")
    total_correct = sum(l.correct_total_paise for l in planned if l.disposition == "affected")
    total_prev_refunded = sum(
        l.previous_refunded_paise for l in planned if l.disposition == "affected"
    )
    total_refund = sum(l.calculated_refund_paise for l in planned)

    plan_hash = compute_plan_hash(
        window=window,
        total_paid_paise=total_paid,
        total_correct_paise=total_correct,
        total_previous_refunded_paise=total_prev_refunded,
        total_refund_paise=total_refund,
        lines=planned,
    )

    return RefundPlanResult(
        agent_action_id=window.agent_action_id,
        total_paid_paise=total_paid,
        total_correct_paise=total_correct,
        total_previous_refunded_paise=total_prev_refunded,
        total_refund_paise=total_refund,
        affected_count=affected_count,
        excluded_count=excluded_count,
        review_count=review_count,
        plan_hash=plan_hash,
        lines=planned,
    )
