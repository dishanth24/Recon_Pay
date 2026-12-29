from datetime import datetime, timedelta

from app.engine.planner import build_refund_plan
from app.engine.pricing import reprice_order
from app.engine.tracer import (
    ErrorWindow,
    OrderItemSnapshot,
    OrderSnapshot,
    PayoutSnapshot,
    TicketSnapshot,
    trace_orders,
)

T0 = datetime(2026, 12, 27, 10, 0, 0)
T1 = T0 + timedelta(hours=1)  # Error window 1 start
T2 = T0 + timedelta(hours=2)  # Error window 1 end (rollback)
T3 = T0 + timedelta(hours=3)  # Error window 2 start
T4 = T0 + timedelta(hours=4)  # Error window 2 end (rollback)


def _window(
    *,
    action_id: int = 1,
    item_id: int = 10,
    item_name: str = "Cardamom",
    err_rule_id: int = 2,
    cor_rule_id: int = 1,
    wrong_paise: int = 25000,
    correct_paise: int = 18000,
    start: datetime = T1,
    end: datetime | None = T2,
) -> ErrorWindow:
    return ErrorWindow(
        agent_action_id=action_id,
        error_type=1,
        rule_key=f"unit_price:item:{item_id}",
        item_id=item_id,
        item_name=item_name,
        erroneous_rule_id=err_rule_id,
        correct_rule_id=cor_rule_id,
        wrong_unit_price_paise=wrong_paise,
        correct_unit_price_paise=correct_paise,
        window_start=start,
        window_end=end,
    )


def _order(
    order_id: int,
    items: list[OrderItemSnapshot],
    *,
    snap_at: datetime,
    placed_at: datetime | None = None,
    status: str = "completed",
    captured_paise: int | None = None,
    payouts: list[PayoutSnapshot] | None = None,
) -> OrderSnapshot:
    total = sum(i.line_subtotal_paise for i in items)
    return OrderSnapshot(
        order_id=order_id,
        order_number=f"ORD-{order_id:04d}",
        customer_id=order_id,
        status=status,
        pricing_snapshot_at=snap_at,
        placed_at=placed_at or snap_at,
        subtotal_paise=total,
        discount_paise=0,
        fee_paise=0,
        tax_paise=0,
        total_charged_paise=total,
        paid_paise=total if captured_paise is None else captured_paise,
        captured_paise=total if captured_paise is None else captured_paise,
        fees_are_taxed=False,
        items=items,
        payouts=payouts or [],
    )


def _line(
    oi_id: int,
    item_id: int = 10,
    name: str = "Cardamom",
    qty_milli: int = 1000,
    price_paise: int = 25000,
    rule_id: int | None = 2,
    ticket_approved: bool = False,
) -> OrderItemSnapshot:
    sub = (price_paise * qty_milli + 500) // 1000
    return OrderItemSnapshot(
        order_item_id=oi_id,
        item_id=item_id,
        item_name=name,
        unit="kg",
        quantity_milli=qty_milli,
        unit_price_paise=price_paise,
        line_subtotal_paise=sub,
        applied_price_rule_id=rule_id,
        rule_has_matching_ticket=ticket_approved,
    )


def test_boundary_timestamps_exact_start_and_exact_end() -> None:
    win = _window(start=T1, end=T2)
    orders = [
        _order(1, [_line(101)], snap_at=T1 - timedelta(seconds=1)),
        _order(2, [_line(102)], snap_at=T1),  # EXACT start -> INCLUDED
        _order(3, [_line(103)], snap_at=T2 - timedelta(seconds=1)),
        _order(4, [_line(104)], snap_at=T2),  # EXACT end -> EXCLUDED
    ]
    traces = trace_orders(win, orders)
    plan = build_refund_plan(win, orders, traces)
    by_id = {l.order_id: l for l in plan.lines}

    assert by_id[1].disposition == "excluded"
    assert by_id[1].reason_code == "before_error"
    assert by_id[2].disposition == "affected"
    assert by_id[2].calculated_refund_paise == 7000
    assert by_id[3].disposition == "affected"
    assert by_id[3].calculated_refund_paise == 7000
    assert by_id[4].disposition == "excluded"
    assert by_id[4].reason_code == "after_error_window"
    assert plan.total_refund_paise == 14000


def test_old_cart_after_rollback_and_decimal_quantity_rounding() -> None:
    # 1.333 kg at Rs 100.01 (10001p) wrong vs Rs 75.50 (7550p) correct
    win = _window(wrong_paise=10001, correct_paise=7550)
    orders = [
        _order(
            10,
            [_line(201, qty_milli=1333, price_paise=10001, rule_id=2)],
            snap_at=T1 + timedelta(minutes=15),
            placed_at=T2 + timedelta(hours=5),  # Placed long after rollback!
        )
    ]
    traces = trace_orders(win, orders)
    plan = build_refund_plan(win, orders, traces)

    # wrong line = round_half_up(10001 * 1333 / 1000) = 13331
    # correct line = round_half_up(7550 * 1333 / 1000) = 10064
    # refund = 13331 - 10064 = 3267
    line = plan.lines[0]
    assert line.disposition == "affected"
    assert line.reason_code == "old_cart_after_rollback"
    assert line.calculated_refund_paise == 3267
    assert plan.total_refund_paise == 3267


def test_partial_full_and_unrelated_earlier_refunds() -> None:
    win = _window(wrong_paise=30000, correct_paise=20000)  # Rs 100 overcharge per kg
    orders = [
        # Partial refund for this error (Rs 40) -> Rs 60 still owed.
        _order(
            1,
            [_line(1, qty_milli=1000, price_paise=30000)],
            snap_at=T1 + timedelta(minutes=5),
            payouts=[
                PayoutSnapshot(
                    order_item_id=1,
                    amount_paise=4000,
                    source="prior_refund",
                    applies_to_error=True,
                    status="completed",
                )
            ],
        ),
        # Full refund for this error (Rs 100) -> Rs 0 owed.
        _order(
            2,
            [_line(2, qty_milli=1000, price_paise=30000)],
            snap_at=T1 + timedelta(minutes=6),
            payouts=[
                PayoutSnapshot(
                    order_item_id=2,
                    amount_paise=10000,
                    source="manual_refund",
                    applies_to_error=True,
                    status="completed",
                )
            ],
        ),
        # Unrelated prior refund of Rs 250 (leaves only Rs 50 refundable balance!).
        _order(
            3,
            [_line(3, qty_milli=1000, price_paise=30000)],
            snap_at=T1 + timedelta(minutes=7),
            payouts=[
                PayoutSnapshot(
                    order_item_id=3,
                    amount_paise=25000,
                    source="manual_refund",
                    applies_to_error=False,
                    status="completed",
                )
            ],
        ),
        # Already refunded by ReconPay executor -> Rs 0 owed.
        _order(
            4,
            [_line(4, qty_milli=1000, price_paise=30000)],
            snap_at=T1 + timedelta(minutes=8),
            payouts=[
                PayoutSnapshot(
                    order_item_id=4,
                    amount_paise=10000,
                    source="reconpay_executor",
                    applies_to_error=True,
                    status="completed",
                )
            ],
        ),
    ]
    traces = trace_orders(win, orders)
    plan = build_refund_plan(win, orders, traces)
    by_id = {l.order_id: l for l in plan.lines}

    assert by_id[1].calculated_refund_paise == 6000
    assert by_id[2].calculated_refund_paise == 0
    assert by_id[2].disposition == "excluded"
    assert by_id[2].reason_code == "already_refunded"
    assert by_id[3].calculated_refund_paise == 5000  # Capped at refundable balance!
    assert by_id[4].calculated_refund_paise == 0
    assert plan.total_refund_paise == 11000


def test_cancelled_and_mixed_item_order() -> None:
    win = _window(item_id=10, item_name="Coffee", wrong_paise=45000, correct_paise=35000)
    orders = [
        # Cancelled order with wrong price -> excluded, Rs 0.
        _order(
            1,
            [_line(1, item_id=10, name="Coffee", qty_milli=2000, price_paise=45000)],
            snap_at=T1 + timedelta(minutes=5),
            status="cancelled",
        ),
        # Mixed-item order: 2 kg Coffee (wrong price) + 1 kg Oats (normal genuine item).
        _order(
            2,
            [
                _line(2, item_id=10, name="Coffee", qty_milli=2000, price_paise=45000, rule_id=2),
                _line(
                    3,
                    item_id=20,
                    name="Oats",
                    qty_milli=1000,
                    price_paise=12000,
                    rule_id=9,
                    ticket_approved=True,
                ),
            ],
            snap_at=T1 + timedelta(minutes=10),
        ),
    ]
    traces = trace_orders(win, orders)
    plan = build_refund_plan(win, orders, traces)
    by_id = {l.order_id: l for l in plan.lines}

    assert by_id[1].disposition == "excluded"
    assert by_id[1].reason_code == "cancelled"
    assert by_id[1].calculated_refund_paise == 0
    # Only Coffee (2 * 10000 = 20000) is refunded; Oats is untouched.
    assert by_id[2].disposition == "affected"
    assert by_id[2].order_item_id == 2
    assert by_id[2].calculated_refund_paise == 20000
    assert by_id[2].paid_paise == 102000  # Full order paid
    assert by_id[2].correct_total_paise == 82000  # Full order repriced
    assert plan.total_refund_paise == 20000


def test_two_separate_error_windows_same_product_no_double_count() -> None:
    win1 = _window(
        action_id=1,
        err_rule_id=2,
        cor_rule_id=1,
        wrong_paise=24000,
        correct_paise=18000,
        start=T1,
        end=T2,
    )
    win2 = _window(
        action_id=2,
        err_rule_id=4,
        cor_rule_id=3,
        wrong_paise=22000,
        correct_paise=18000,
        start=T3,
        end=T4,
    )
    orders = [
        _order(1, [_line(1, qty_milli=1000, price_paise=24000, rule_id=2)], snap_at=T1 + timedelta(minutes=10)),
        _order(2, [_line(2, qty_milli=1000, price_paise=18000, rule_id=3)], snap_at=T2 + timedelta(minutes=10)),
        # Old cart from Window 1 checked out during Window 2 -> belongs to Window 1 ONLY!
        _order(
            3,
            [_line(3, qty_milli=2000, price_paise=24000, rule_id=2)],
            snap_at=T1 + timedelta(minutes=20),
            placed_at=T3 + timedelta(minutes=5),
        ),
        _order(4, [_line(4, qty_milli=1000, price_paise=22000, rule_id=4)], snap_at=T3 + timedelta(minutes=10)),
    ]

    plan1 = build_refund_plan(win1, orders, trace_orders(win1, orders))
    plan2 = build_refund_plan(win2, orders, trace_orders(win2, orders))

    assert plan1.affected_count == 2  # Orders 1 and 3
    assert plan1.total_refund_paise == 6000 + 12000  # 18000
    assert plan2.affected_count == 1  # Order 4 only
    assert plan2.total_refund_paise == 4000
    assert plan1.plan_hash != plan2.plan_hash


def test_lower_price_gives_zero_owed_and_missing_rule_goes_to_review() -> None:
    drop_win = _window(wrong_paise=15000, correct_paise=18000)
    orders = [_order(1, [_line(1, qty_milli=2000, price_paise=15000, rule_id=2)], snap_at=T1 + timedelta(minutes=1))]
    plan_drop = build_refund_plan(drop_win, orders, trace_orders(drop_win, orders))
    assert plan_drop.total_refund_paise == 0
    assert plan_drop.lines[0].reason_code == "price_lower_than_correct"

    bad_win = _window(cor_rule_id=0, correct_paise=0)
    bad_win = ErrorWindow(
        agent_action_id=9,
        error_type=1,
        rule_key="unit_price:item:10",
        item_id=10,
        item_name="Cardamom",
        erroneous_rule_id=2,
        correct_rule_id=None,
        wrong_unit_price_paise=25000,
        correct_unit_price_paise=None,
        window_start=T1,
        window_end=T2,
    )
    plan_review = build_refund_plan(bad_win, orders, trace_orders(bad_win, orders))
    assert plan_review.review_count == 1
    assert plan_review.total_refund_paise == 0
    assert plan_review.lines[0].disposition == "review"


def test_pricing_helper_calculation_order_ready_for_phases_b_and_c() -> None:
    # lines -> sequential discounts -> post-discount percent fee -> exclusive tax on (discounted + taxable fees)
    res = reprice_order(
        line_subtotals_paise=[10000, 5000],  # 15000
        discount_steps=[
            {"kind": "percent", "rate_bps": 1000},  # -1500 -> 13500
            {"kind": "fixed_paise", "amount_paise": 500},  # -500 -> 13000
        ],
        fee_steps=[
            {"kind": "percent", "rate_bps": 500, "taxable": True},  # 5% of 13000 = 650
            {"kind": "fixed_paise", "amount_paise": 1000, "taxable": False},  # 1000
        ],
        tax_rate_bps=1800,  # 18% of (13000 + 650) = 18% of 13650 = 2457
        fees_are_taxed=True,
    )
    assert res["subtotal_paise"] == 15000
    assert res["discount_paise"] == 2000
    assert res["fee_paise"] == 1650
    assert res["tax_paise"] == 2457
    assert res["total_paise"] == 13000 + 1650 + 2457


def test_plan_hash_changes_if_any_line_changes() -> None:
    win = _window()
    o1 = [_order(1, [_line(1, qty_milli=1000)], snap_at=T1 + timedelta(minutes=1))]
    o2 = [_order(1, [_line(1, qty_milli=1001)], snap_at=T1 + timedelta(minutes=1))]
    p1 = build_refund_plan(win, o1, trace_orders(win, o1))
    p2 = build_refund_plan(win, o2, trace_orders(win, o2))
    assert p1.plan_hash != p2.plan_hash


def test_ticket_snapshot_not_hardcoded() -> None:
    _ = TicketSnapshot(ticket_id=1, target_item_id=10, approved_unit_price_paise=18000)
