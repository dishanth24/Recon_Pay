"""Public token-only customer refund notice API (/me/:token).

No display-name lookup. No PIN required. Exposes ONLY this token holder's own data.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.catalog import iso_utc
from app.models.incident import Incident, RefundPayout, RefundPlanLine
from app.models.order import Customer, Order, OrderItem

router = APIRouter(prefix="/api/v1/me", tags=["me"])


@router.get("/{public_token}")
def get_customer_notice(
    public_token: str, db: Session = Depends(get_db)
) -> dict[str, Any]:
    token = public_token.strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Refund notice not found."
        )

    customer = db.execute(
        select(Customer).where(Customer.public_token == token)
    ).scalar_one_or_none()
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid or unknown refund notice token.",
        )

    orders = db.execute(
        select(Order)
        .where(Order.customer_id == customer.id)
        .order_by(Order.placed_at.desc(), Order.id.desc())
    ).scalars().all()

    order_ids = [o.id for o in orders]
    items_by_order: dict[int, list[OrderItem]] = {}
    payouts_by_order: dict[int, list[RefundPayout]] = {}
    all_payouts: list[RefundPayout] = []
    if order_ids:
        for oi in db.execute(
            select(OrderItem)
            .where(OrderItem.order_id.in_(order_ids))
            .order_by(OrderItem.order_id, OrderItem.id)
        ).scalars().all():
            items_by_order.setdefault(oi.order_id, []).append(oi)
        all_payouts = db.execute(
            select(RefundPayout)
            .where(RefundPayout.order_id.in_(order_ids), RefundPayout.status == "completed")
            .order_by(RefundPayout.order_id, RefundPayout.id.desc())
        ).scalars().all()
        for p in all_payouts:
            payouts_by_order.setdefault(p.order_id, []).append(p)

    plan_ids = list({p.plan_id for p in all_payouts if p.plan_id is not None})
    plan_lines_by_key: dict[tuple[int, int, str], RefundPlanLine] = {}
    if plan_ids and order_ids:
        for pl in db.execute(
            select(RefundPlanLine).where(
                RefundPlanLine.plan_id.in_(plan_ids),
                RefundPlanLine.order_id.in_(order_ids),
            )
        ).scalars().all():
            plan_lines_by_key.setdefault((pl.plan_id, pl.order_id, pl.dedup_key), pl)

    incident_ids = list({p.incident_id for p in all_payouts if p.incident_id is not None})
    incidents_by_id = (
        {
            inc.id: inc
            for inc in db.execute(
                select(Incident).where(Incident.id.in_(incident_ids))
            ).scalars().all()
        }
        if incident_ids
        else {}
    )

    orders_out: list[dict[str, Any]] = []
    total_returned_paise = 0

    for order in orders:
        items = items_by_order.get(order.id, [])
        payouts = payouts_by_order.get(order.id, [])

        refunds_out = []
        order_refunded = 0
        for p in payouts:
            order_refunded += p.amount_paise
            total_returned_paise += p.amount_paise
            breakdown: list[dict[str, Any]] = []
            inc_code = None
            if p.plan_id is not None:
                plan_line = plan_lines_by_key.get((p.plan_id, order.id, p.dedup_key))
                if plan_line is not None:
                    breakdown = plan_line.breakdown_json or []
            if p.incident_id is not None:
                inc = incidents_by_id.get(p.incident_id)
                inc_code = inc.incident_code if inc else None

            refunds_out.append(
                {
                    "id": p.id,
                    "amount_paise": p.amount_paise,
                    "source": p.source,
                    "incident_code": inc_code,
                    "reason": p.reason,
                    "executed_at": iso_utc(p.executed_at),
                    "breakdown": breakdown,
                }
            )

        orders_out.append(
            {
                "id": order.id,
                "order_number": order.order_number,
                "status": order.status,
                "paid_paise": order.paid_paise,
                "refunded_paise": order_refunded,
                "pricing_snapshot_at": iso_utc(order.pricing_snapshot_at),
                "placed_at": iso_utc(order.placed_at),
                "items": [
                    {
                        "name": oi.item_name_snapshot,
                        "unit": oi.unit_snapshot,
                        "quantity_milli": oi.quantity_milli,
                        "unit_price_paise": oi.unit_price_paise,
                        "line_subtotal_paise": oi.line_subtotal_paise,
                    }
                    for oi in items
                ],
                "refunds": refunds_out,
            }
        )

    return {
        "display_name": customer.display_name,
        "wallet_balance_paise": customer.wallet_balance_paise,
        "total_returned_paise": total_returned_paise,
        "currency": "INR",
        "note": "Simulated wallet only — no real bank transfers.",
        "orders": orders_out,
    }
