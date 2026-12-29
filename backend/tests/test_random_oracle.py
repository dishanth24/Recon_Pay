"""Independent reference oracle fuzzing 600 random Error Type 1 scenarios.

Must NOT import app.engine.pricing, app.engine.tracer, or app.engine.planner math helpers.
Uses Python Decimal with ROUND_HALF_UP directly as an independent cross-check.
"""

import random
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.engine.planner import build_refund_plan
from app.engine.tracer import (
    ErrorWindow,
    OrderItemSnapshot,
    OrderSnapshot,
    PayoutSnapshot,
    trace_orders,
)


def _oracle_line_paise(unit_price_paise: int, qty_milli: int) -> int:
    return int(
        (Decimal(unit_price_paise) * Decimal(qty_milli) / Decimal(1000)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def _oracle_expected_refund(
    win: ErrorWindow, orders: list[OrderSnapshot]
) -> tuple[int, int, int, int]:
    affected = 0
    excluded = 0
    review = 0
    total_refund = 0

    for order in orders:
        captured = order.captured_paise
        all_refunded = sum(p.amount_paise for p in order.payouts if p.status == "completed")
        rem_balance = max(0, captured - all_refunded)

        matched_any = False
        for item in order.items:
            if item.item_id != win.item_id:
                continue
            matched_any = True
            if order.status == "cancelled":
                excluded += 1
                continue
            if order.pricing_snapshot_at < win.window_start:
                excluded += 1
                continue
            if win.window_end is not None and order.pricing_snapshot_at >= win.window_end:
                excluded += 1
                continue
            if item.applied_price_rule_id != win.erroneous_rule_id:
                excluded += 1
                continue
            if win.correct_unit_price_paise is None:
                review += 1
                continue
            if win.wrong_unit_price_paise <= win.correct_unit_price_paise:
                excluded += 1
                continue

            wrong_sub = _oracle_line_paise(item.unit_price_paise, item.quantity_milli)
            correct_sub = _oracle_line_paise(win.correct_unit_price_paise, item.quantity_milli)
            prior_for_error = sum(
                p.amount_paise
                for p in order.payouts
                if p.status == "completed"
                and (p.order_item_id is None or p.order_item_id == item.order_item_id)
                and (p.applies_to_error or p.source == "reconpay_executor")
            )
            owed = max(0, wrong_sub - correct_sub - prior_for_error)
            owed = min(owed, rem_balance)
            if owed == 0:
                excluded += 1
            else:
                affected += 1
                total_refund += owed
                rem_balance -= owed

        if not matched_any:
            excluded += 1

    return affected, excluded, review, total_refund


def test_600_random_scenarios_match_independent_oracle() -> None:
    rng = random.Random(20261227)
    base = datetime(2026, 12, 1, 9, 0, 0)
    product_names = ["Almonds", "Olive Oil", "Basmati", "Apples", "Coffee", "Honey", "Sugar", "Flour"]

    for seed_idx in range(600):
        item_id = rng.randint(1, 50)
        other_item_id = item_id + 100
        correct_paise = rng.randint(100, 150000)
        # Mix price rises (~80%) and price drops/equal (~20%).
        delta = rng.randint(-30000, 50000)
        wrong_paise = max(100, correct_paise + delta)

        start = base + timedelta(minutes=rng.randint(10, 120))
        has_end = rng.random() > 0.15
        end = start + timedelta(minutes=rng.randint(15, 240)) if has_end else None

        win = ErrorWindow(
            agent_action_id=seed_idx + 1,
            error_type=1,
            rule_key=f"unit_price:item:{item_id}",
            item_id=item_id,
            item_name=rng.choice(product_names),
            erroneous_rule_id=200 + seed_idx,
            correct_rule_id=100 + seed_idx,
            wrong_unit_price_paise=wrong_paise,
            correct_unit_price_paise=correct_paise,
            window_start=start,
            window_end=end,
        )

        orders: list[OrderSnapshot] = []
        oi_counter = 1
        num_orders = rng.randint(1, 14)
        for o_idx in range(num_orders):
            # Pick timing covering before, exact start, during, exact end, after, and old carts.
            timing_kind = rng.choice(
                ["before", "exact_start", "during", "old_cart", "exact_end", "after"]
            )
            if timing_kind == "before":
                snap = start - timedelta(seconds=rng.randint(1, 3600))
                placed = snap
                rule_id = win.correct_rule_id
                unit_price = correct_paise
            elif timing_kind == "exact_start":
                snap = start
                placed = snap
                rule_id = win.erroneous_rule_id
                unit_price = wrong_paise
            elif timing_kind == "during":
                span = int((end - start).total_seconds()) - 1 if end else 7200
                offset = rng.randint(0, max(0, span))
                snap = start + timedelta(seconds=offset)
                placed = snap
                rule_id = win.erroneous_rule_id
                unit_price = wrong_paise
            elif timing_kind == "old_cart" and end is not None:
                span = max(1, int((end - start).total_seconds()) - 1)
                snap = start + timedelta(seconds=rng.randint(0, span))
                placed = end + timedelta(minutes=rng.randint(1, 180))
                rule_id = win.erroneous_rule_id
                unit_price = wrong_paise
            elif timing_kind == "exact_end" and end is not None:
                snap = end
                placed = snap
                rule_id = win.correct_rule_id + 9000
                unit_price = correct_paise
            else:
                snap = (end or start) + timedelta(minutes=rng.randint(1, 180))
                placed = snap
                rule_id = win.correct_rule_id + 9000
                unit_price = correct_paise

            # Decide whether this order has the target product, another product, or mixed.
            mix = rng.choice(["target_only", "other_only", "mixed"])
            items: list[OrderItemSnapshot] = []
            if mix in ("target_only", "mixed"):
                qty_milli = rng.randint(100, 12500)
                sub = _oracle_line_paise(unit_price, qty_milli)
                items.append(
                    OrderItemSnapshot(
                        order_item_id=oi_counter,
                        item_id=item_id,
                        item_name=win.item_name,
                        unit="kg",
                        quantity_milli=qty_milli,
                        unit_price_paise=unit_price,
                        line_subtotal_paise=sub,
                        applied_price_rule_id=rule_id,
                        rule_has_matching_ticket=False,
                    )
                )
                oi_counter += 1
            if mix in ("other_only", "mixed"):
                other_qty = rng.randint(1000, 5000)
                other_price = rng.randint(500, 25000)
                items.append(
                    OrderItemSnapshot(
                        order_item_id=oi_counter,
                        item_id=other_item_id,
                        item_name="Other Item",
                        unit="item",
                        quantity_milli=other_qty,
                        unit_price_paise=other_price,
                        line_subtotal_paise=_oracle_line_paise(other_price, other_qty),
                        applied_price_rule_id=777,
                        rule_has_matching_ticket=rng.random() > 0.5,
                    )
                )
                oi_counter += 1

            total_paise = sum(i.line_subtotal_paise for i in items)
            cancelled = rng.random() < 0.15
            payouts: list[PayoutSnapshot] = []
            if total_paise > 0 and rng.random() < 0.35:
                amt = rng.randint(1, total_paise)
                target_oi = rng.choice([None, items[0].order_item_id])
                payouts.append(
                    PayoutSnapshot(
                        order_item_id=target_oi,
                        amount_paise=amt,
                        source=rng.choice(["prior_refund", "manual_refund", "reconpay_executor"]),
                        applies_to_error=rng.random() > 0.3,
                        status="completed",
                    )
                )

            orders.append(
                OrderSnapshot(
                    order_id=o_idx + 1,
                    order_number=f"ORD-{o_idx + 1:04d}",
                    customer_id=o_idx + 1,
                    status="cancelled" if cancelled else "completed",
                    pricing_snapshot_at=snap,
                    placed_at=placed,
                    subtotal_paise=total_paise,
                    discount_paise=0,
                    fee_paise=0,
                    tax_paise=0,
                    total_charged_paise=total_paise,
                    paid_paise=total_paise,
                    captured_paise=total_paise,
                    fees_are_taxed=False,
                    items=items,
                    payouts=payouts,
                )
            )

        exp_aff, exp_exc, exp_rev, exp_total = _oracle_expected_refund(win, orders)
        traces = trace_orders(win, orders)
        plan = build_refund_plan(win, orders, traces)

        assert plan.affected_count == exp_aff, f"scenario {seed_idx} affected mismatch"
        assert plan.excluded_count == exp_exc, f"scenario {seed_idx} excluded mismatch"
        assert plan.review_count == exp_rev, f"scenario {seed_idx} review mismatch"
        assert plan.total_refund_paise == exp_total, f"scenario {seed_idx} total mismatch"
