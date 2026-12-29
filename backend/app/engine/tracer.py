"""Pure deterministic Tracer (no DB, no AI, no hardcoded domain/product strings)."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class TicketSnapshot:
    ticket_id: int
    target_item_id: int | None
    approved_unit_price_paise: int | None


@dataclass(frozen=True)
class ErrorWindow:
    agent_action_id: int
    error_type: int
    rule_key: str
    item_id: int | None
    item_name: str
    erroneous_rule_id: int | None
    correct_rule_id: int | None
    wrong_unit_price_paise: int | None
    correct_unit_price_paise: int | None
    window_start: datetime
    window_end: datetime | None


@dataclass(frozen=True)
class OrderItemSnapshot:
    order_item_id: int
    item_id: int
    item_name: str
    unit: str
    quantity_milli: int
    unit_price_paise: int
    line_subtotal_paise: int
    applied_price_rule_id: int | None
    rule_has_matching_ticket: bool = False


@dataclass(frozen=True)
class PayoutSnapshot:
    order_item_id: int | None
    amount_paise: int
    source: str
    applies_to_error: bool
    status: str = "completed"


@dataclass(frozen=True)
class OrderSnapshot:
    order_id: int
    order_number: str
    customer_id: int
    status: str
    pricing_snapshot_at: datetime
    placed_at: datetime
    subtotal_paise: int
    discount_paise: int
    fee_paise: int
    tax_paise: int
    total_charged_paise: int
    paid_paise: int
    captured_paise: int
    fees_are_taxed: bool
    items: list[OrderItemSnapshot] = field(default_factory=list)
    payouts: list[PayoutSnapshot] = field(default_factory=list)


@dataclass(frozen=True)
class TraceEntry:
    order_id: int
    order_number: str
    order_item_id: int | None
    dedup_key: str
    disposition: str  # "affected" | "excluded" | "review"
    reason_code: str
    reason_text: str


def _is_old_cart_after_rollback(order: OrderSnapshot, window: ErrorWindow) -> bool:
    return (
        window.window_end is not None
        and order.pricing_snapshot_at < window.window_end
        and order.placed_at >= window.window_end
    )


def trace_orders(window: ErrorWindow, orders: list[OrderSnapshot]) -> list[TraceEntry]:
    """Deterministically trace orders affected by an Error Type 1 window.

    Boundary rule: half-open interval [window_start, window_end).
    - Exact window_start: INCLUDED (new wrong rule already active).
    - Exact window_end: EXCLUDED (rollback rule already active).
    - Old carts saved inside [window_start, window_end) and placed after window_end: INCLUDED.
    """
    entries: list[TraceEntry] = []

    for order in sorted(orders, key=lambda o: o.order_id):
        if window.error_type != 1:
            entries.append(
                TraceEntry(
                    order_id=order.order_id,
                    order_number=order.order_number,
                    order_item_id=None,
                    dedup_key=f"order:{order.order_id}:type{window.error_type}",
                    disposition="review",
                    reason_code="unsupported_error_type",
                    reason_text=f"Error type {window.error_type} requires manual review in Phase A.",
                )
            )
            continue

        matched_target = False
        for item in order.items:
            if window.item_id is None or item.item_id != window.item_id:
                continue
            matched_target = True
            dedup_key = f"item:{item.order_item_id}"

            if order.status == "cancelled":
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="excluded",
                        reason_code="cancelled",
                        reason_text="Order was cancelled.",
                    )
                )
                continue

            if order.pricing_snapshot_at < window.window_start:
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="excluded",
                        reason_code="before_error",
                        reason_text="Cart price was locked before the error started.",
                    )
                )
                continue

            if (
                window.window_end is not None
                and order.pricing_snapshot_at >= window.window_end
            ):
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="excluded",
                        reason_code="after_error_window",
                        reason_text="Order price was locked at or after rollback.",
                    )
                )
                continue

            if (
                window.erroneous_rule_id is not None
                and item.applied_price_rule_id is not None
                and item.applied_price_rule_id != window.erroneous_rule_id
            ):
                code = (
                    "genuine_rise_with_ticket"
                    if item.rule_has_matching_ticket
                    else "different_price_rule"
                )
                text = (
                    "Order used a price rule with a matching approved work ticket."
                    if item.rule_has_matching_ticket
                    else "Order used a different price rule than the erroneous change."
                )
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="excluded",
                        reason_code=code,
                        reason_text=text,
                    )
                )
                continue

            if (
                window.erroneous_rule_id is not None
                and item.applied_price_rule_id is None
                and window.wrong_unit_price_paise is not None
                and item.unit_price_paise != window.wrong_unit_price_paise
            ):
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="excluded",
                        reason_code="different_price_paid",
                        reason_text="Unit price charged does not match the erroneous price.",
                    )
                )
                continue

            if window.correct_unit_price_paise is None or window.wrong_unit_price_paise is None:
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="review",
                        reason_code="missing_rule_data",
                        reason_text="Missing approved or erroneous rule price needed to recalculate.",
                    )
                )
                continue

            if window.wrong_unit_price_paise <= window.correct_unit_price_paise:
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="excluded",
                        reason_code="price_lower_than_correct",
                        reason_text=(
                            "Charged unit price is lower than or equal to the approved price; ₹0 owed."
                        ),
                    )
                )
                continue

            if _is_old_cart_after_rollback(order, window):
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="affected",
                        reason_code="old_cart_after_rollback",
                        reason_text="Cart price was locked during the error and checked out after rollback.",
                    )
                )
            else:
                entries.append(
                    TraceEntry(
                        order_id=order.order_id,
                        order_number=order.order_number,
                        order_item_id=item.order_item_id,
                        dedup_key=dedup_key,
                        disposition="affected",
                        reason_code="wrong_unit_price",
                        reason_text="Order item was priced under the erroneous agent rule.",
                    )
                )

        if not matched_target:
            has_genuine = any(i.rule_has_matching_ticket for i in order.items)
            entries.append(
                TraceEntry(
                    order_id=order.order_id,
                    order_number=order.order_number,
                    order_item_id=None,
                    dedup_key=f"order:{order.order_id}:excluded",
                    disposition="excluded",
                    reason_code=(
                        "genuine_rise_with_ticket" if has_genuine else "unaffected_product"
                    ),
                    reason_text=(
                        "Order contains a product whose price rise has a matching approved ticket."
                        if has_genuine
                        else "Order does not contain the affected product."
                    ),
                )
            )

    return entries
