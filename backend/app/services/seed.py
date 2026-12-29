import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR, REPO_ROOT
from app.engine.money import line_subtotal_paise
from app.models.catalog import AgentAction, DomainPack, Item, PricingRule, WorkTicket
from app.models.incident import Incident, RefundPayout, RefundPlan, RefundPlanLine
from app.models.order import Customer, Order, OrderItem, OrderPayment
from app.models.system import AuditLog
from app.services.audit_log import record_audit_log
from app.services.rules import create_unit_price_rule, item_price_rule_key


def _resolve_data_file(filename: str, fallback_rel: str) -> Path:
    """Prefer bundled backend/data/ so standalone Vercel backend deploys work cleanly."""
    bundled = Path(BACKEND_DIR) / "data" / filename
    if bundled.exists():
        return bundled
    return Path(REPO_ROOT) / fallback_rel


def _load_grocery_config() -> dict[str, Any]:
    return json.loads(_resolve_data_file("grocery.json", "domain-packs/grocery.json").read_text(encoding="utf-8"))


def _load_demo_json() -> dict[str, Any]:
    return json.loads(_resolve_data_file("demo.json", "sample-data/demo.json").read_text(encoding="utf-8"))


def _load_full_catalog() -> dict[str, Any]:
    path = _resolve_data_file("catalog.json", "domain-packs/catalog.json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    grocery = _load_grocery_config()
    return {"categories": [{"key": "Grocery", "label": "Grocery", "icon": "shopping-basket"}], "items": grocery["sample_items"]}


def _make_customer(db: Session, pack_id: int, name: str, suffix: str) -> Customer:
    cust = Customer(
        pack_id=pack_id,
        public_token=f"tok_{suffix}_{secrets.token_urlsafe(12)}",
        display_name=name,
        wallet_balance_paise=0,
    )
    db.add(cust)
    db.flush()
    return cust


def seed_grocery_if_empty(db: Session) -> DomainPack:
    existing = db.execute(
        select(DomainPack).where(DomainPack.slug == "grocery")
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    config = _load_grocery_config()
    demo = _load_demo_json()

    pack = DomainPack(
        slug=config["slug"],
        name=config["name"],
        description=config.get("description", ""),
        is_custom=False,
        is_active=True,
        config_json=config,
    )
    db.add(pack)
    db.flush()

    # Deterministic timeline anchored relative to now (UTC naive).
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    t_seed = now - timedelta(hours=3)
    t_error_start = now - timedelta(hours=2)
    t_genuine_rise = t_error_start + timedelta(minutes=10)
    t_rollback = now - timedelta(hours=1)

    items_by_name: dict[str, Item] = {}
    catalog = _load_full_catalog()
    for entry in catalog["items"]:
        item = Item(
            pack_id=pack.id,
            code=entry["code"],
            name=entry["name"],
            unit=entry["unit"],
            category=entry.get("category", "Grocery"),
            active=True,
        )
        db.add(item)
        db.flush()
        items_by_name[item.name] = item
        create_unit_price_rule(
            db,
            pack_id=pack.id,
            item=item,
            price_paise=int(entry["initial_price_paise"]),
            source="seed",
            effective_from=t_seed,
        )

    wrong_product_name = demo["product"]
    correct_paise = int(demo["correct_price_rs"]) * 100
    wrong_paise = int(demo["wrong_price_rs"]) * 100

    tomato = items_by_name[wrong_product_name]
    tea = items_by_name["Premium Tea"]
    rice = items_by_name["Rice"]

    # Ticket 1: Approved for Premium Tea -> Rs 140 (agent mistakenly applied it to Tomato).
    ticket_tea = WorkTicket(
        pack_id=pack.id,
        ticket_code="TKT-TEA-140",
        title="Update Premium Tea price to Rs 140",
        body="Approved supplier adjustment: set Premium Tea unit price to Rs 140 per pack.",
        target_rule_type="unit_price",
        target_item_id=tea.id,
        target_rule_key=item_price_rule_key(tea.id),
        approved_params_json={"unit_price_paise": wrong_paise, "unit": tea.unit},
        status="open",
        created_by="manager",
        created_at=t_seed + timedelta(minutes=20),
    )
    db.add(ticket_tea)

    # Ticket 2: Approved genuine price rise for Rice -> Rs 120.
    rice_new_paise = 12000
    ticket_rice = WorkTicket(
        pack_id=pack.id,
        ticket_code="TKT-RICE-120",
        title="Update Rice price to Rs 120",
        body="Approved seasonal adjustment: set Rice unit price to Rs 120 per kg.",
        target_rule_type="unit_price",
        target_item_id=rice.id,
        target_rule_key=item_price_rule_key(rice.id),
        approved_params_json={"unit_price_paise": rice_new_paise, "unit": rice.unit},
        status="applied",
        created_by="manager",
        created_at=t_seed + timedelta(minutes=25),
    )
    db.add(ticket_rice)
    db.flush()

    # Agent action 1: Wrongly applies TKT-TEA-140 to Tomato (claims approved — untrusted!).
    action_err = AgentAction(
        pack_id=pack.id,
        action_code="ACT-001",
        ticket_id=ticket_tea.id,
        agent_name="ShopAgent-v1",
        action_type="update_rule",
        claimed_approved=True,
        summary=f"Applied {ticket_tea.ticket_code}: updated {tomato.name} from Rs {correct_paise // 100} to Rs {wrong_paise // 100}.",
        before_params_json={"unit_price_paise": correct_paise, "item_id": tomato.id},
        after_params_json={"unit_price_paise": wrong_paise, "item_id": tomato.id},
        acted_at=t_error_start,
    )
    db.add(action_err)
    db.flush()

    before_tomato, err_tomato = create_unit_price_rule(
        db,
        pack_id=pack.id,
        item=tomato,
        price_paise=wrong_paise,
        source="agent",
        effective_from=t_error_start,
        ticket_id=ticket_tea.id,
        agent_action_id=action_err.id,
    )
    action_err.before_rule_id = before_tomato.id if before_tomato else None
    action_err.after_rule_id = err_tomato.id

    # Genuine price rise on Rice (proven by matching approved ticket TKT-RICE-120).
    before_rice, genuine_rice_rule = create_unit_price_rule(
        db,
        pack_id=pack.id,
        item=rice,
        price_paise=rice_new_paise,
        source="ticket",
        effective_from=t_genuine_rise,
        ticket_id=ticket_rice.id,
    )
    _ = before_rice

    # Rollback action restoring Tomato to Rs 100.
    action_rollback = AgentAction(
        pack_id=pack.id,
        action_code="ACT-002",
        ticket_id=None,
        agent_name="ManagerRollback",
        action_type="rollback_rule",
        claimed_approved=True,
        summary=f"Rolled back {action_err.action_code}: restored {tomato.name} to Rs {correct_paise // 100}.",
        before_params_json={"unit_price_paise": wrong_paise, "item_id": tomato.id},
        after_params_json={"unit_price_paise": correct_paise, "item_id": tomato.id},
        acted_at=t_rollback,
    )
    db.add(action_rollback)
    db.flush()

    _, restored_tomato = create_unit_price_rule(
        db,
        pack_id=pack.id,
        item=tomato,
        price_paise=correct_paise,
        source="rollback",
        effective_from=t_rollback,
        agent_action_id=action_rollback.id,
    )
    action_rollback.before_rule_id = err_tomato.id
    action_rollback.after_rule_id = restored_tomato.id
    action_err.reverted_by_action_id = action_rollback.id

    # Seed the 7 orders from sample-data/demo.json using real pricing rules & timestamps.
    demo_names = ["Aarav", "Bhavna", "Chirag", "Divya", "Esha", "Farhan", "Gauri"]
    for idx, spec in enumerate(demo["orders"]):
        order_id_num = int(spec["id"])
        cust = _make_customer(db, pack.id, demo_names[idx % len(demo_names)], f"demo{order_id_num}")
        product_name = spec.get("product", wrong_product_name)
        item = items_by_name[product_name]
        qty_milli = int(float(spec.get("kg", 1)) * 1000)
        paid_paise = int(spec["paid_rs"]) * 100
        refunded_paise = int(spec.get("refunded_rs", 0)) * 100
        cancelled = bool(spec.get("cancelled", False))
        when = spec["when"]

        if when == "before_error":
            snap_at = t_error_start - timedelta(minutes=20)
            placed_at = snap_at
            applied_rule = before_tomato
        elif when == "old_cart_after_rollback":
            snap_at = t_error_start + timedelta(minutes=25)
            placed_at = t_rollback + timedelta(minutes=15)
            applied_rule = err_tomato
        elif product_name == "Rice":
            snap_at = t_genuine_rise + timedelta(minutes=15)
            placed_at = snap_at
            applied_rule = genuine_rice_rule
        else:
            snap_at = t_error_start + timedelta(minutes=5 * order_id_num)
            placed_at = snap_at
            applied_rule = err_tomato

        unit_price_paise = int(applied_rule.params_json["unit_price_paise"]) if applied_rule else paid_paise
        sub = line_subtotal_paise(unit_price_paise, qty_milli)

        order_status = "cancelled" if cancelled else ("partially_refunded" if refunded_paise > 0 else "completed")
        order = Order(
            pack_id=pack.id,
            order_number=f"ORD-{order_id_num:04d}",
            customer_id=cust.id,
            status=order_status,
            payment_reference=f"PAY-DEMO-{order_id_num:04d}",
            pricing_snapshot_at=snap_at,
            placed_at=placed_at,
            subtotal_paise=sub,
            discount_paise=0,
            fee_paise=0,
            tax_paise=0,
            total_charged_paise=sub,
            paid_paise=paid_paise,
            fees_are_taxed_snapshot=False,
            adjustments_json=[],
            applied_rules_json={
                "unit_price_rule_ids": [applied_rule.id] if applied_rule else [],
                "seed_note": when,
            },
            created_at=placed_at,
        )
        db.add(order)
        db.flush()

        order_item = OrderItem(
            order_id=order.id,
            item_id=item.id,
            item_name_snapshot=item.name,
            unit_snapshot=item.unit,
            quantity_milli=qty_milli,
            unit_price_paise=unit_price_paise,
            line_subtotal_paise=sub,
            line_discount_paise=0,
            applied_price_rule_id=applied_rule.id if applied_rule else None,
            created_at=placed_at,
        )
        db.add(order_item)
        db.flush()

        payment = OrderPayment(
            order_id=order.id,
            payment_reference=f"PAY-DEMO-{order_id_num:04d}",
            payment_purpose="order_settlement",
            amount_paise=paid_paise,
            status="captured",
            paid_at=placed_at,
            created_at=placed_at,
        )
        db.add(payment)

        if refunded_paise > 0:
            db.add(
                RefundPayout(
                    pack_id=pack.id,
                    incident_id=None,
                    agent_action_id=None,
                    plan_id=None,
                    order_id=order.id,
                    order_item_id=order_item.id,
                    order_payment_id=None,
                    customer_id=cust.id,
                    dedup_key=f"prior:item:{order_item.id}:seed",
                    source="prior_refund",
                    applies_to_error=True,
                    amount_paise=refunded_paise,
                    status="completed",
                    reason="Prior partial refund issued for overcharge.",
                    executed_at=placed_at + timedelta(minutes=10),
                )
            )
            cust.wallet_balance_paise += refunded_paise

    record_audit_log(
        db,
        action="demo.seeded",
        entity_type="domain_pack",
        entity_id=pack.id,
        actor_type="system",
        actor_label="seed",
        pack_id=pack.id,
        payload={"orders": len(demo["orders"]), "items": len(items_by_name)},
    )
    try:
        db.commit()
    except IntegrityError:
        # Safe if two Vercel cold starts race on initial seeding — never wipe existing data!
        db.rollback()
        existing_after = db.execute(
            select(DomainPack).where(DomainPack.slug == "grocery")
        ).scalar_one_or_none()
        if existing_after is not None:
            return existing_after
        raise
    return pack


def ensure_mixup_demo_items(db: Session) -> None:
    """Non-destructively add Apple (Rs 120/kg) and Banana (Rs 180/kg) if missing.

    Never overwrites existing prices or live data on already-seeded databases.
    """
    pack = db.execute(
        select(DomainPack).where(DomainPack.slug == "grocery")
    ).scalar_one_or_none()
    if pack is None:
        return

    catalog = _load_full_catalog()
    target_names = ("Apple", "Banana")
    created_any = False
    for entry in catalog["items"]:
        if entry["name"] not in target_names:
            continue
        existing = db.execute(
            select(Item).where(
                Item.pack_id == pack.id,
                Item.name == entry["name"],
            )
        ).scalar_one_or_none()
        if existing is not None:
            continue
        code = entry["code"]
        code_taken = db.execute(
            select(Item).where(Item.pack_id == pack.id, Item.code == code)
        ).scalar_one_or_none()
        if code_taken is not None:
            continue
        item = Item(
            pack_id=pack.id,
            code=code,
            name=entry["name"],
            unit=entry["unit"],
            category=entry.get("category", "Grocery"),
            active=True,
        )
        db.add(item)
        db.flush()
        create_unit_price_rule(
            db,
            pack_id=pack.id,
            item=item,
            price_paise=int(entry["initial_price_paise"]),
            source="seed",
        )
        created_any = True

    if created_any:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()


def reset_grocery_demo(db: Session) -> DomainPack:
    # Clear dependent tables in FK-safe order.
    db.execute(delete(AuditLog))
    db.execute(delete(RefundPayout))
    db.execute(delete(RefundPlanLine))
    db.execute(delete(RefundPlan))
    db.execute(delete(Incident))
    db.execute(delete(OrderPayment))
    db.execute(delete(OrderItem))
    db.execute(delete(Order))
    db.execute(delete(Customer))

    # Break circular references between pricing_rules and agent_actions.
    db.execute(
        update(AgentAction).values(
            before_rule_id=None, after_rule_id=None, reverted_by_action_id=None
        )
    )
    db.execute(update(PricingRule).values(agent_action_id=None))
    db.execute(delete(PricingRule))
    db.execute(delete(AgentAction))
    db.execute(delete(WorkTicket))
    db.execute(delete(Item))
    db.execute(delete(DomainPack))
    db.commit()

    return seed_grocery_if_empty(db)
