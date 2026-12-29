import re
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import require_manager_pin
from app.db import get_db
from app.engine.money import parse_rupees_to_paise
from app.models.catalog import AgentAction, Item, PricingRule, WorkTicket, iso_utc, utcnow
from app.models.incident import Incident, RefundPayout
from app.models.order import Customer, Order, OrderItem, OrderPayment
from app.schemas.api import (
    AgentSimulateRequest,
    GenuinePriceChangeRequest,
    ItemCreateRequest,
    ItemUpdateRequest,
    ManualRefundRequest,
    PriceMixupRequest,
    TicketCreateRequest,
)
from app.services.audit_log import record_audit_log
from app.services.mixup import (
    DETECTED_BY_LABEL,
    auto_process_mixup_after_rollback,
    detect_and_create_mixup_incident,
    get_latest_approved_unit_price_rule,
)
from app.services.rules import (
    create_unit_price_rule,
    get_active_pack,
    get_current_unit_price_rule,
    item_price_rule_key,
    serialize_rule,
    ticket_matches_price_change,
)
from app.services.seed import reset_grocery_demo

router = APIRouter(
    prefix="/api/v1",
    tags=["control"],
    dependencies=[Depends(require_manager_pin)],
)


def _slug_code(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "_", name.strip()).strip("_").upper()
    return (base or "ITEM")[:48]


def _serialize_orders_bulk(db: Session, orders: list[Order]) -> list[dict[str, Any]]:
    if not orders:
        return []
    order_ids = [o.id for o in orders]
    cust_ids = list({o.customer_id for o in orders})

    custs_by_id = {
        c.id: c
        for c in db.execute(select(Customer).where(Customer.id.in_(cust_ids))).scalars().all()
    }
    items_by_order: dict[int, list[OrderItem]] = {}
    for oi in db.execute(
        select(OrderItem)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.order_id, OrderItem.id)
    ).scalars().all():
        items_by_order.setdefault(oi.order_id, []).append(oi)

    payouts_by_order: dict[int, list[RefundPayout]] = {}
    for p in db.execute(
        select(RefundPayout)
        .where(RefundPayout.order_id.in_(order_ids))
        .order_by(RefundPayout.order_id, RefundPayout.id)
    ).scalars().all():
        payouts_by_order.setdefault(p.order_id, []).append(p)

    captured_rows = db.execute(
        select(OrderPayment.order_id, func.coalesce(func.sum(OrderPayment.amount_paise), 0))
        .where(OrderPayment.order_id.in_(order_ids), OrderPayment.status == "captured")
        .group_by(OrderPayment.order_id)
    ).all()
    captured_by_order = {int(oid): int(total) for oid, total in captured_rows}

    out: list[dict[str, Any]] = []
    for order in orders:
        cust = custs_by_id.get(order.customer_id)
        items = items_by_order.get(order.id, [])
        payouts = payouts_by_order.get(order.id, [])
        captured = captured_by_order.get(order.id, 0)
        refunded_total = sum(p.amount_paise for p in payouts if p.status == "completed")
        out.append(
            {
                "id": order.id,
                "order_number": order.order_number,
                "customer_display_name": cust.display_name if cust else "Unknown",
                "status": order.status,
                "payment_reference": order.payment_reference,
                "from_saved_cart": order.saved_cart_jti is not None
                or (order.applied_rules_json or {}).get("seed_note") == "old_cart_after_rollback",
                "pricing_snapshot_at": iso_utc(order.pricing_snapshot_at),
                "placed_at": iso_utc(order.placed_at),
                "subtotal_paise": order.subtotal_paise,
                "total_charged_paise": order.total_charged_paise,
                "paid_paise": order.paid_paise,
                "captured_paise": captured,
                "refunded_paise": refunded_total,
                "refundable_balance_paise": max(0, captured - refunded_total),
                "items": [
                    {
                        "id": oi.id,
                        "item_id": oi.item_id,
                        "item_name": oi.item_name_snapshot,
                        "unit": oi.unit_snapshot,
                        "quantity_milli": oi.quantity_milli,
                        "unit_price_paise": oi.unit_price_paise,
                        "line_subtotal_paise": oi.line_subtotal_paise,
                        "applied_price_rule_id": oi.applied_price_rule_id,
                    }
                    for oi in items
                ],
                "refunds": [
                    {
                        "id": p.id,
                        "amount_paise": p.amount_paise,
                        "source": p.source,
                        "applies_to_error": p.applies_to_error,
                        "reason": p.reason,
                        "status": p.status,
                        "executed_at": iso_utc(p.executed_at),
                    }
                    for p in payouts
                ],
            }
        )
    return out


def _serialize_order(db: Session, order: Order) -> dict[str, Any]:
    return _serialize_orders_bulk(db, [order])[0]


@router.get("/control/state")
def get_control_state(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    items = db.execute(
        select(Item).where(Item.pack_id == pack.id).order_by(Item.id)
    ).scalars().all()
    rules = db.execute(
        select(PricingRule)
        .where(PricingRule.pack_id == pack.id)
        .order_by(PricingRule.effective_from.desc(), PricingRule.id.desc())
    ).scalars().all()
    tickets = db.execute(
        select(WorkTicket)
        .where(WorkTicket.pack_id == pack.id)
        .order_by(WorkTicket.id.desc())
    ).scalars().all()
    actions = db.execute(
        select(AgentAction)
        .where(AgentAction.pack_id == pack.id)
        .order_by(AgentAction.acted_at.desc(), AgentAction.id.desc())
    ).scalars().all()

    items_by_id = {i.id: i for i in items}
    current_rule_by_item: dict[int, PricingRule] = {}
    for r in rules:
        if (
            r.rule_type == "unit_price"
            and r.effective_to is None
            and r.item_id is not None
        ):
            existing = current_rule_by_item.get(r.item_id)
            if existing is None or r.version > existing.version:
                current_rule_by_item[r.item_id] = r

    serialized_items = []
    for item in items:
        curr = current_rule_by_item.get(item.id)
        serialized_items.append(
            {
                "id": item.id,
                "code": item.code,
                "name": item.name,
                "category": item.category or "Grocery",
                "unit": item.unit,
                "active": item.active,
                "current_price_paise": int((curr.params_json or {})["unit_price_paise"])
                if curr
                else None,
                "current_rule_source": curr.source if curr else None,
                "current_rule_id": curr.id if curr else None,
            }
        )

    order_count = db.execute(
        select(func.count(Order.id)).where(Order.pack_id == pack.id)
    ).scalar() or 0

    tickets_by_id = {t.id: t for t in tickets}
    serialized_rules = []
    for r in rules:
        row = serialize_rule(r)
        tkt = tickets_by_id.get(r.ticket_id) if r.ticket_id else None
        row["approved_by"] = tkt.created_by if (r.source == "ticket" and tkt) else None
        serialized_rules.append(row)

    mixup_incidents = db.execute(
        select(Incident)
        .where(Incident.pack_id == pack.id)
        .order_by(Incident.id.desc())
    ).scalars().all()
    actions_by_id = {a.id: a for a in actions}
    mixup_alerts = []
    for inc in mixup_incidents:
        inv = inc.investigation_json or {}
        if inv.get("mode") != "auto_mixup":
            continue
        act = actions_by_id.get(inc.agent_action_id) if inc.agent_action_id else None
        if inc.status == "completed":
            continue
        mixup_alerts.append(
            {
                "incident_id": inc.id,
                "incident_code": inc.incident_code,
                "badge_label": inv.get("badge_label", DETECTED_BY_LABEL),
                "alert_message": inv.get("alert_message", inc.complaint_text),
                "reasoning": inv.get("reasoning", ""),
                "ai_cached": inc.ai_cached,
                "agent_action_id": inc.agent_action_id,
                "action_code": act.action_code if act else None,
                "is_rolled_back": bool(act and act.reverted_by_action_id is not None),
                "status": inc.status,
                "still_owed_paise": max(0, inc.total_owed_paise - inc.total_refunded_paise),
                "affected_item_name": inv.get("affected_item_name"),
                "source_item_name": inv.get("source_item_name"),
                "approved_price_paise": inv.get("approved_price_paise"),
                "wrong_price_paise": inv.get("wrong_price_paise"),
                "created_at": iso_utc(inc.created_at),
            }
        )

    return {
        "pack": {
            "id": pack.id,
            "slug": pack.slug,
            "name": pack.name,
            "currency": "INR",
            "unit_options": pack.config_json.get("unit_options", ["kg", "item", "pack"]),
            "fees_are_taxed": bool(pack.config_json.get("fees_are_taxed", False)),
            "tax_rate_bps": int(pack.config_json.get("default_tax_rate_bps", 0)),
        },
        "order_count": int(order_count),
        "items": serialized_items,
        "rules": serialized_rules,
        "mixup_alerts": mixup_alerts,
        "tickets": [
            {
                "id": t.id,
                "ticket_code": t.ticket_code,
                "title": t.title,
                "body": t.body,
                "target_rule_type": t.target_rule_type,
                "target_item_id": t.target_item_id,
                "target_item_name": items_by_id[t.target_item_id].name
                if t.target_item_id in items_by_id
                else None,
                "approved_price_paise": (t.approved_params_json or {}).get("unit_price_paise"),
                "status": t.status,
                "created_at": iso_utc(t.created_at),
            }
            for t in tickets
        ],
        "agent_actions": [
            {
                "id": a.id,
                "action_code": a.action_code,
                "ticket_id": a.ticket_id,
                "agent_name": a.agent_name,
                "action_type": a.action_type,
                "claimed_approved": a.claimed_approved,
                "summary": a.summary,
                "before_rule_id": a.before_rule_id,
                "after_rule_id": a.after_rule_id,
                "before_params": a.before_params_json,
                "after_params": a.after_params_json,
                "acted_at": iso_utc(a.acted_at),
                "reverted_by_action_id": a.reverted_by_action_id,
                "can_rollback": a.action_type == "update_rule"
                and a.reverted_by_action_id is None
                and a.before_rule_id is not None,
            }
            for a in actions
        ],
    }


@router.post("/control/items", status_code=status.HTTP_201_CREATED)
def create_item(
    payload: ItemCreateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    name = payload.name.strip()
    unit = payload.unit.strip()
    if not name or not unit:
        raise HTTPException(status_code=422, detail="Name and unit are required.")
    try:
        price_paise = parse_rupees_to_paise(payload.initial_price_rs)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    code = (payload.code or _slug_code(name)).strip().upper()
    exists = db.execute(
        select(Item).where(Item.pack_id == pack.id, Item.code == code)
    ).scalar_one_or_none()
    if exists is not None:
        raise HTTPException(status_code=409, detail=f"Product code '{code}' already exists.")

    item = Item(
        pack_id=pack.id,
        code=code,
        name=name,
        unit=unit,
        category=payload.category.strip() or "Grocery",
        active=True,
    )
    db.add(item)
    db.flush()
    _, rule = create_unit_price_rule(
        db, pack_id=pack.id, item=item, price_paise=price_paise, source="manual"
    )
    record_audit_log(
        db,
        action="item.created",
        entity_type="item",
        entity_id=item.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        payload={"name": name, "unit": unit, "price_paise": price_paise},
    )
    db.commit()
    return {
        "id": item.id,
        "code": item.code,
        "name": item.name,
        "category": item.category,
        "unit": item.unit,
        "active": item.active,
        "current_price_paise": price_paise,
        "current_rule_id": rule.id,
    }


@router.patch("/control/items/{item_id}")
def update_item(
    item_id: int, payload: ItemUpdateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    item = db.execute(
        select(Item).where(Item.id == item_id, Item.pack_id == pack.id)
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    if payload.name is not None:
        if not payload.name.strip():
            raise HTTPException(status_code=422, detail="Product name cannot be empty.")
        item.name = payload.name.strip()
    if payload.unit is not None:
        if not payload.unit.strip():
            raise HTTPException(status_code=422, detail="Unit cannot be empty.")
        item.unit = payload.unit.strip()
    if payload.active is not None:
        item.active = payload.active
    record_audit_log(
        db,
        action="item.updated",
        entity_type="item",
        entity_id=item.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        payload={"name": item.name, "unit": item.unit, "active": item.active},
    )
    db.commit()
    return {"id": item.id, "name": item.name, "unit": item.unit, "active": item.active}


@router.post("/control/tickets", status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: TicketCreateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    item = db.execute(
        select(Item).where(Item.id == payload.target_item_id, Item.pack_id == pack.id)
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Target product not found.")
    try:
        approved_paise = parse_rupees_to_paise(payload.approved_price_rs)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    code = (
        payload.ticket_code.strip().upper()
        if payload.ticket_code and payload.ticket_code.strip()
        else f"TKT-{secrets.token_hex(3).upper()}"
    )
    if (
        db.execute(
            select(WorkTicket).where(
                WorkTicket.pack_id == pack.id, WorkTicket.ticket_code == code
            )
        ).scalar_one_or_none()
        is not None
    ):
        raise HTTPException(status_code=409, detail=f"Ticket code '{code}' already exists.")

    ticket = WorkTicket(
        pack_id=pack.id,
        ticket_code=code,
        title=payload.title.strip(),
        body=payload.body.strip(),
        target_rule_type="unit_price",
        target_item_id=item.id,
        target_rule_key=item_price_rule_key(item.id),
        approved_params_json={"unit_price_paise": approved_paise, "unit": item.unit},
        status="open",
        created_by="manager",
    )
    db.add(ticket)
    db.flush()
    record_audit_log(
        db,
        action="ticket.created",
        entity_type="work_ticket",
        entity_id=ticket.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        payload={"ticket_code": code, "item_id": item.id, "approved_paise": approved_paise},
    )
    db.commit()
    return {
        "id": ticket.id,
        "ticket_code": ticket.ticket_code,
        "title": ticket.title,
        "target_item_id": item.id,
        "approved_price_paise": approved_paise,
        "status": ticket.status,
    }


@router.post("/control/rules/price-change", status_code=status.HTTP_201_CREATED)
def apply_genuine_price_change(
    payload: GenuinePriceChangeRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    item = db.execute(
        select(Item).where(Item.id == payload.item_id, Item.pack_id == pack.id)
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    try:
        new_paise = parse_rupees_to_paise(payload.new_price_rs)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    approver = (payload.approver_label or "manager").strip() or "manager"
    ticket: WorkTicket | None = None
    if payload.ticket_id is not None:
        ticket = db.execute(
            select(WorkTicket).where(
                WorkTicket.id == payload.ticket_id, WorkTicket.pack_id == pack.id
            )
        ).scalar_one_or_none()
        if not ticket_matches_price_change(ticket, item.id, new_paise):
            raise HTTPException(
                status_code=400,
                detail="Selected ticket does not match this product and price.",
            )
        ticket.status = "applied"
    else:
        ticket = WorkTicket(
            pack_id=pack.id,
            ticket_code=f"TKT-{secrets.token_hex(3).upper()}",
            title=f"Approved price update for {item.name}",
            body=payload.note.strip() or f"Manager-approved unit price update for {item.name}.",
            target_rule_type="unit_price",
            target_item_id=item.id,
            target_rule_key=item_price_rule_key(item.id),
            approved_params_json={"unit_price_paise": new_paise, "unit": item.unit},
            status="applied",
            created_by=approver,
        )
        db.add(ticket)
        db.flush()

    _, new_rule = create_unit_price_rule(
        db,
        pack_id=pack.id,
        item=item,
        price_paise=new_paise,
        source="ticket",
        ticket_id=ticket.id,
    )
    record_audit_log(
        db,
        action="rule.price_changed_with_ticket",
        entity_type="pricing_rule",
        entity_id=new_rule.id,
        actor_type="manager",
        actor_label=approver,
        pack_id=pack.id,
        payload={
            "item_id": item.id,
            "ticket_id": ticket.id,
            "new_price_paise": new_paise,
            "approved_by": approver,
        },
    )
    db.commit()
    rule_data = serialize_rule(new_rule)
    rule_data["approved_by"] = ticket.created_by
    return {
        "rule": rule_data,
        "ticket_code": ticket.ticket_code,
        "approved_by": ticket.created_by,
        "alert_created": False,
    }


@router.post("/control/price-mixup", status_code=status.HTTP_201_CREATED)
def apply_price_mixup(
    payload: PriceMixupRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Simulate a backend glitch copying a higher-priced source item's price onto another item."""
    if payload.affected_item_id == payload.source_item_id:
        raise HTTPException(
            status_code=422, detail="Select two different products for a price mix-up."
        )

    pack = get_active_pack(db)
    affected = db.execute(
        select(Item).where(Item.id == payload.affected_item_id, Item.pack_id == pack.id)
    ).scalar_one_or_none()
    if affected is None:
        raise HTTPException(status_code=404, detail="Affected product not found.")
    source = db.execute(
        select(Item).where(Item.id == payload.source_item_id, Item.pack_id == pack.id)
    ).scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail="Source product not found.")

    affected_rule = get_current_unit_price_rule(db, pack.id, affected.id)
    source_rule = get_current_unit_price_rule(db, pack.id, source.id)
    if affected_rule is None or source_rule is None:
        raise HTTPException(
            status_code=409, detail="Both products must have an active price rule."
        )

    old_paise = int((affected_rule.params_json or {})["unit_price_paise"])
    wrong_paise = int((source_rule.params_json or {})["unit_price_paise"])
    if wrong_paise <= old_paise:
        raise HTTPException(
            status_code=422,
            detail="Source product must have a higher price than the affected product.",
        )

    action_count = db.execute(
        select(func.count(AgentAction.id)).where(AgentAction.pack_id == pack.id)
    ).scalar() or 0
    action_code = f"MIX-{action_count + 1:03d}"
    while (
        db.execute(
            select(AgentAction).where(
                AgentAction.pack_id == pack.id, AgentAction.action_code == action_code
            )
        ).scalar_one_or_none()
        is not None
    ):
        action_code = f"MIX-{secrets.token_hex(3).upper()}"

    now = utcnow()
    summary = (
        f"Price mix-up glitch: {affected.name} set to {source.name}'s price "
        f"(Rs {old_paise / 100:.2f} -> Rs {wrong_paise / 100:.2f}) without approval."
    )
    action = AgentAction(
        pack_id=pack.id,
        action_code=action_code,
        ticket_id=None,
        agent_name="CatalogSyncGlitch",
        action_type="update_rule",
        claimed_approved=False,
        summary=summary,
        before_params_json={"unit_price_paise": old_paise, "item_id": affected.id},
        after_params_json={
            "unit_price_paise": wrong_paise,
            "item_id": affected.id,
            "source_item_id": source.id,
            "source_item_name": source.name,
            "source_rule_id": source_rule.id,
            "source_price_paise": wrong_paise,
            "mixup": True,
        },
        acted_at=now,
    )
    db.add(action)
    db.flush()

    old_rule, new_rule = create_unit_price_rule(
        db,
        pack_id=pack.id,
        item=affected,
        price_paise=wrong_paise,
        source="agent",
        effective_from=now,
        ticket_id=None,
        agent_action_id=action.id,
    )
    action.before_rule_id = old_rule.id if old_rule else None
    action.after_rule_id = new_rule.id

    record_audit_log(
        db,
        action="price_mixup.applied",
        entity_type="agent_action",
        entity_id=action.id,
        actor_type="system",
        actor_label="CatalogSyncGlitch",
        pack_id=pack.id,
        payload={
            "action_code": action.action_code,
            "affected_item_id": affected.id,
            "affected_item_name": affected.name,
            "source_item_id": source.id,
            "source_item_name": source.name,
            "old_price_paise": old_paise,
            "wrong_price_paise": wrong_paise,
            "acted_at": iso_utc(now),
        },
    )

    incident = detect_and_create_mixup_incident(
        db,
        pack_id=pack.id,
        action=action,
        new_rule=new_rule,
        preferred_source_item_id=source.id,
    )
    db.commit()

    return {
        "id": action.id,
        "action_code": action.action_code,
        "affected_item_id": affected.id,
        "affected_item_name": affected.name,
        "source_item_id": source.id,
        "source_item_name": source.name,
        "old_price_paise": old_paise,
        "wrong_price_paise": wrong_paise,
        "acted_at": iso_utc(now),
        "new_rule_id": new_rule.id,
        "detected_incident": (
            {
                "id": incident.id,
                "incident_code": incident.incident_code,
                "badge_label": DETECTED_BY_LABEL,
                "alert_message": (incident.investigation_json or {}).get("alert_message"),
                "reasoning": (incident.investigation_json or {}).get("reasoning"),
                "ai_cached": incident.ai_cached,
            }
            if incident is not None
            else None
        ),
    }


@router.post("/control/agent-actions/simulate", status_code=status.HTTP_201_CREATED)
def simulate_agent_mistake(
    payload: AgentSimulateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    item = db.execute(
        select(Item).where(Item.id == payload.target_item_id, Item.pack_id == pack.id)
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Target product not found.")
    try:
        wrong_paise = parse_rupees_to_paise(payload.wrong_price_rs)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    ticket: WorkTicket | None = None
    if payload.ticket_id is not None:
        ticket = db.execute(
            select(WorkTicket).where(
                WorkTicket.id == payload.ticket_id, WorkTicket.pack_id == pack.id
            )
        ).scalar_one_or_none()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Referenced ticket not found.")

    prev = get_current_unit_price_rule(db, pack.id, item.id)
    if prev is None:
        raise HTTPException(status_code=409, detail="Product has no active price rule.")
    prev_paise = int((prev.params_json or {})["unit_price_paise"])
    if prev_paise == wrong_paise:
        raise HTTPException(
            status_code=422,
            detail="Simulated new price must differ from the current price.",
        )

    action_count = db.execute(
        select(func.count(AgentAction.id)).where(AgentAction.pack_id == pack.id)
    ).scalar() or 0
    action_code = f"ACT-{action_count + 1:03d}"
    while (
        db.execute(
            select(AgentAction).where(
                AgentAction.pack_id == pack.id, AgentAction.action_code == action_code
            )
        ).scalar_one_or_none()
        is not None
    ):
        action_code = f"ACT-{secrets.token_hex(3).upper()}"

    now = utcnow()
    summary = payload.summary.strip() or (
        f"Applied {ticket.ticket_code if ticket else 'no ticket'} to {item.name}: "
        f"{prev_paise / 100:.2f} -> {wrong_paise / 100:.2f}."
    )
    action = AgentAction(
        pack_id=pack.id,
        action_code=action_code,
        ticket_id=ticket.id if ticket else None,
        agent_name=payload.agent_name.strip(),
        action_type="update_rule",
        claimed_approved=payload.claimed_approved,
        summary=summary,
        before_params_json={"unit_price_paise": prev_paise, "item_id": item.id},
        after_params_json={"unit_price_paise": wrong_paise, "item_id": item.id},
        acted_at=now,
    )
    db.add(action)
    db.flush()

    old_rule, new_rule = create_unit_price_rule(
        db,
        pack_id=pack.id,
        item=item,
        price_paise=wrong_paise,
        source="agent",
        effective_from=now,
        ticket_id=ticket.id if ticket else None,
        agent_action_id=action.id,
    )
    action.before_rule_id = old_rule.id if old_rule else None
    action.after_rule_id = new_rule.id

    record_audit_log(
        db,
        action="agent_action.simulated",
        entity_type="agent_action",
        entity_id=action.id,
        actor_type="agent",
        actor_label=action.agent_name,
        pack_id=pack.id,
        payload={
            "action_code": action.action_code,
            "ticket_id": action.ticket_id,
            "claimed_approved": action.claimed_approved,
            "item_id": item.id,
            "before_paise": prev_paise,
            "after_paise": wrong_paise,
        },
    )
    detected_incident = detect_and_create_mixup_incident(
        db,
        pack_id=pack.id,
        action=action,
        new_rule=new_rule,
    )
    db.commit()
    return {
        "id": action.id,
        "action_code": action.action_code,
        "before_price_paise": prev_paise,
        "after_price_paise": wrong_paise,
        "claimed_approved": action.claimed_approved,
        "new_rule_id": new_rule.id,
        "detected_incident_id": detected_incident.id if detected_incident else None,
    }


@router.post("/control/agent-actions/{action_id}/rollback")
def rollback_agent_action(
    action_id: int, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    action = db.execute(
        select(AgentAction).where(AgentAction.id == action_id, AgentAction.pack_id == pack.id)
    ).scalar_one_or_none()
    if action is None:
        raise HTTPException(status_code=404, detail="Agent action not found.")
    if action.reverted_by_action_id is not None:
        raise HTTPException(status_code=409, detail="This action has already been rolled back.")
    if action.before_rule_id is None:
        raise HTTPException(status_code=409, detail="No previous rule version exists to restore.")

    before_rule = db.get(PricingRule, action.before_rule_id)
    if before_rule is None or before_rule.item_id is None:
        raise HTTPException(status_code=409, detail="Previous rule record is missing.")
    item = db.get(Item, before_rule.item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Target product not found.")

    approved_rule = get_latest_approved_unit_price_rule(
        db,
        pack_id=pack.id,
        item_id=item.id,
        before_rule_id=action.after_rule_id,
    )
    restore_source = approved_rule or before_rule
    restore_paise = int((restore_source.params_json or {})["unit_price_paise"])
    now = utcnow()
    rb_action = AgentAction(
        pack_id=pack.id,
        action_code=f"RBK-{action.action_code}",
        ticket_id=None,
        agent_name="ManagerRollback",
        action_type="rollback_rule",
        claimed_approved=True,
        summary=f"Rolled back {action.action_code}: restored {item.name} to Rs {restore_paise / 100:.2f}.",
        before_params_json=action.after_params_json,
        after_params_json={"unit_price_paise": restore_paise, "item_id": item.id},
        acted_at=now,
    )
    db.add(rb_action)
    db.flush()

    prev_rule, restored_rule = create_unit_price_rule(
        db,
        pack_id=pack.id,
        item=item,
        price_paise=restore_paise,
        source="rollback",
        effective_from=now,
        agent_action_id=rb_action.id,
    )
    rb_action.before_rule_id = prev_rule.id if prev_rule else None
    rb_action.after_rule_id = restored_rule.id
    action.reverted_by_action_id = rb_action.id

    record_audit_log(
        db,
        action="agent_action.rolled_back",
        entity_type="agent_action",
        entity_id=action.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        payload={"rollback_action_id": rb_action.id, "restored_price_paise": restore_paise},
    )

    auto_incident = db.execute(
        select(Incident).where(Incident.agent_action_id == action.id)
    ).scalar_one_or_none()
    auto_plan = None
    if (
        auto_incident is not None
        and (auto_incident.investigation_json or {}).get("mode") == "auto_mixup"
    ):
        auto_plan = auto_process_mixup_after_rollback(
            db, incident=auto_incident, action=action
        )

    db.commit()
    return {
        "rolled_back_action_id": action.id,
        "rollback_action_code": rb_action.action_code,
        "item_id": item.id,
        "restored_price_paise": restore_paise,
        "message": "System fixed. Customers aren't.",
        "auto_incident": (
            {
                "id": auto_incident.id,
                "incident_code": auto_incident.incident_code,
                "status": auto_incident.status,
                "total_refund_paise": auto_plan.total_refund_paise if auto_plan else 0,
                "affected_count": auto_plan.affected_count if auto_plan else 0,
                "audit_verdict": auto_plan.audit_verdict if auto_plan else None,
            }
            if auto_incident is not None and auto_plan is not None
            else None
        ),
    }


@router.get("/orders")
def list_orders(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    orders = db.execute(
        select(Order)
        .where(Order.pack_id == pack.id)
        .order_by(Order.placed_at.desc(), Order.id.desc())
    ).scalars().all()
    return {"orders": _serialize_orders_bulk(db, orders)}


@router.get("/orders/{order_id}")
def get_order_detail(order_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    order = db.execute(
        select(Order).where(Order.id == order_id, Order.pack_id == pack.id)
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return _serialize_order(db, order)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    order = db.execute(
        select(Order).where(Order.id == order_id, Order.pack_id == pack.id)
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.status == "cancelled":
        raise HTTPException(status_code=409, detail="Order is already cancelled.")

    order.status = "cancelled"
    record_audit_log(
        db,
        action="order.cancelled",
        entity_type="order",
        entity_id=order.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        payload={"order_number": order.order_number},
    )
    db.commit()
    return _serialize_order(db, order)


@router.post("/orders/{order_id}/manual-refund", status_code=status.HTTP_201_CREATED)
def add_manual_refund(
    order_id: int, payload: ManualRefundRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    order = db.execute(
        select(Order).where(Order.id == order_id, Order.pack_id == pack.id)
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    try:
        amount_paise = parse_rupees_to_paise(payload.amount_rs)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    captured = db.execute(
        select(func.coalesce(func.sum(OrderPayment.amount_paise), 0)).where(
            OrderPayment.order_id == order.id,
            OrderPayment.status == "captured",
        )
    ).scalar() or 0
    already_refunded = db.execute(
        select(func.coalesce(func.sum(RefundPayout.amount_paise), 0)).where(
            RefundPayout.order_id == order.id,
            RefundPayout.status == "completed",
        )
    ).scalar() or 0
    refundable_balance = max(0, int(captured) - int(already_refunded))
    if amount_paise > refundable_balance:
        raise HTTPException(
            status_code=422,
            detail=f"Refund exceeds refundable balance (₹{refundable_balance / 100:.2f}).",
        )

    order_item_id = payload.order_item_id
    if order_item_id is not None:
        oi = db.execute(
            select(OrderItem).where(
                OrderItem.id == order_item_id, OrderItem.order_id == order.id
            )
        ).scalar_one_or_none()
        if oi is None:
            raise HTTPException(status_code=404, detail="Order item not found on this order.")

    payout = RefundPayout(
        pack_id=pack.id,
        incident_id=None,
        agent_action_id=None,
        plan_id=None,
        order_id=order.id,
        order_item_id=order_item_id,
        order_payment_id=None,
        customer_id=order.customer_id,
        dedup_key=f"manual:{order.id}:{secrets.token_hex(6)}",
        source="manual_refund",
        applies_to_error=payload.applies_to_error,
        amount_paise=amount_paise,
        status="completed",
        reason=payload.reason.strip() or "Manual prior refund",
    )
    db.add(payout)

    customer = db.get(Customer, order.customer_id)
    if customer is not None:
        customer.wallet_balance_paise += amount_paise

    if order.status != "cancelled":
        if int(already_refunded) + amount_paise >= int(captured):
            order.status = "refunded"
        else:
            order.status = "partially_refunded"

    record_audit_log(
        db,
        action="refund.manual_recorded",
        entity_type="order",
        entity_id=order.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        payload={
            "amount_paise": amount_paise,
            "applies_to_error": payload.applies_to_error,
            "order_item_id": order_item_id,
        },
    )
    db.commit()
    return _serialize_order(db, order)


@router.post("/demo/reset")
def reset_demo(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = reset_grocery_demo(db)
    return {
        "reset": True,
        "pack_slug": pack.slug,
        "message": "Grocery demo reset to clean seed data.",
    }


@router.get("/activity")
def get_activity_feed(db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.models.system import AuditLog

    rows = db.execute(
        select(AuditLog).order_by(AuditLog.id.desc()).limit(25)
    ).scalars().all()
    return {
        "events": [
            {
                "id": r.id,
                "action": r.action,
                "actor_type": r.actor_type,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "created_at": iso_utc(r.created_at),
            }
            for r in rows
        ]
    }
