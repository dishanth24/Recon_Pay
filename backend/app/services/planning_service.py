"""Thin DB adapter bridging SQLAlchemy rows to the pure tracer & planner engine."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.planner import RefundPlanResult, build_refund_plan
from app.engine.tracer import (
    ErrorWindow,
    OrderItemSnapshot,
    OrderSnapshot,
    PayoutSnapshot,
    trace_orders,
)
from app.models.catalog import AgentAction, Item, PricingRule, WorkTicket
from app.models.incident import RefundPayout
from app.models.order import Order, OrderItem, OrderPayment
from app.services.rules import ticket_matches_price_change


def build_error_window_from_db(db: Session, agent_action_id: int) -> ErrorWindow:
    action = db.get(AgentAction, agent_action_id)
    if action is None:
        raise ValueError(f"Agent action {agent_action_id} not found.")

    after_rule = db.get(PricingRule, action.after_rule_id) if action.after_rule_id else None
    before_rule = db.get(PricingRule, action.before_rule_id) if action.before_rule_id else None

    item_id = (
        after_rule.item_id
        if after_rule and after_rule.item_id is not None
        else (before_rule.item_id if before_rule else None)
    )
    item = db.get(Item, item_id) if item_id is not None else None

    wrong_price = (
        int(after_rule.params_json["unit_price_paise"])
        if after_rule and "unit_price_paise" in (after_rule.params_json or {})
        else None
    )
    correct_price = (
        int(before_rule.params_json["unit_price_paise"])
        if before_rule and "unit_price_paise" in (before_rule.params_json or {})
        else None
    )

    window_end = after_rule.effective_to if after_rule else None
    if window_end is None and action.reverted_by_action_id is not None:
        rb = db.get(AgentAction, action.reverted_by_action_id)
        if rb is not None:
            window_end = rb.acted_at

    return ErrorWindow(
        agent_action_id=action.id,
        error_type=1,
        rule_key=after_rule.rule_key if after_rule else (before_rule.rule_key if before_rule else ""),
        item_id=item_id,
        item_name=item.name if item else "Unknown",
        erroneous_rule_id=after_rule.id if after_rule else None,
        correct_rule_id=before_rule.id if before_rule else None,
        wrong_unit_price_paise=wrong_price,
        correct_unit_price_paise=correct_price,
        window_start=after_rule.effective_from if after_rule else action.acted_at,
        window_end=window_end,
    )


def load_pack_order_snapshots(db: Session, pack_id: int) -> list[OrderSnapshot]:
    rules = db.execute(
        select(PricingRule).where(PricingRule.pack_id == pack_id)
    ).scalars().all()
    tickets = db.execute(
        select(WorkTicket).where(WorkTicket.pack_id == pack_id)
    ).scalars().all()
    tickets_by_id = {t.id: t for t in tickets}

    rule_has_ticket: dict[int, bool] = {}
    for r in rules:
        tkt = tickets_by_id.get(r.ticket_id) if r.ticket_id else None
        price_paise = (r.params_json or {}).get("unit_price_paise")
        rule_has_ticket[r.id] = (
            r.item_id is not None
            and isinstance(price_paise, int)
            and ticket_matches_price_change(tkt, r.item_id, price_paise)
        )

    orders = db.execute(
        select(Order).where(Order.pack_id == pack_id).order_by(Order.id)
    ).scalars().all()

    snapshots: list[OrderSnapshot] = []
    for order in orders:
        order_items = db.execute(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
        ).scalars().all()
        payouts = db.execute(
            select(RefundPayout)
            .where(RefundPayout.order_id == order.id)
            .order_by(RefundPayout.id)
        ).scalars().all()
        captured = db.execute(
            select(func.coalesce(func.sum(OrderPayment.amount_paise), 0)).where(
                OrderPayment.order_id == order.id,
                OrderPayment.status == "captured",
            )
        ).scalar() or 0

        snapshots.append(
            OrderSnapshot(
                order_id=order.id,
                order_number=order.order_number,
                customer_id=order.customer_id,
                status=order.status,
                pricing_snapshot_at=order.pricing_snapshot_at,
                placed_at=order.placed_at,
                subtotal_paise=order.subtotal_paise,
                discount_paise=order.discount_paise,
                fee_paise=order.fee_paise,
                tax_paise=order.tax_paise,
                total_charged_paise=order.total_charged_paise,
                paid_paise=order.paid_paise,
                captured_paise=int(captured),
                fees_are_taxed=order.fees_are_taxed_snapshot,
                items=[
                    OrderItemSnapshot(
                        order_item_id=oi.id,
                        item_id=oi.item_id,
                        item_name=oi.item_name_snapshot,
                        unit=oi.unit_snapshot,
                        quantity_milli=oi.quantity_milli,
                        unit_price_paise=oi.unit_price_paise,
                        line_subtotal_paise=oi.line_subtotal_paise,
                        applied_price_rule_id=oi.applied_price_rule_id,
                        rule_has_matching_ticket=rule_has_ticket.get(
                            oi.applied_price_rule_id or -1, False
                        ),
                    )
                    for oi in order_items
                ],
                payouts=[
                    PayoutSnapshot(
                        order_item_id=p.order_item_id,
                        amount_paise=p.amount_paise,
                        source=p.source,
                        applies_to_error=p.applies_to_error,
                        status=p.status,
                    )
                    for p in payouts
                ],
            )
        )
    return snapshots


def run_trace_and_plan_for_action(db: Session, agent_action_id: int) -> RefundPlanResult:
    action = db.get(AgentAction, agent_action_id)
    if action is None:
        raise ValueError(f"Agent action {agent_action_id} not found.")
    window = build_error_window_from_db(db, agent_action_id)
    orders = load_pack_order_snapshots(db, action.pack_id)
    traces = trace_orders(window, orders)
    return build_refund_plan(window, orders, traces)
