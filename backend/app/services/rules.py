from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import DomainPack, Item, PricingRule, WorkTicket, utcnow


def item_price_rule_key(item_id: int) -> str:
    return f"unit_price:item:{item_id}"


def get_active_pack(db: Session) -> DomainPack:
    pack = db.execute(
        select(DomainPack).where(DomainPack.is_active.is_(True))
    ).scalar_one_or_none()
    if pack is None:
        pack = db.execute(select(DomainPack).order_by(DomainPack.id)).scalars().first()
    if pack is None:
        raise ValueError("No domain pack is seeded in the database.")
    return pack


def get_current_unit_price_rule(
    db: Session, pack_id: int, item_id: int
) -> PricingRule | None:
    key = item_price_rule_key(item_id)
    return db.execute(
        select(PricingRule)
        .where(
            PricingRule.pack_id == pack_id,
            PricingRule.rule_key == key,
            PricingRule.effective_to.is_(None),
        )
        .order_by(PricingRule.version.desc())
    ).scalars().first()


def get_current_unit_price_rules_by_item(
    db: Session, pack_id: int, item_ids: list[int] | None = None
) -> dict[int, PricingRule]:
    """Fetch active unit-price rules for many items in a single SQL query."""
    stmt = (
        select(PricingRule)
        .where(
            PricingRule.pack_id == pack_id,
            PricingRule.rule_type == "unit_price",
            PricingRule.effective_to.is_(None),
            PricingRule.item_id.is_not(None),
        )
        .order_by(PricingRule.version.desc(), PricingRule.id.desc())
    )
    if item_ids is not None:
        if not item_ids:
            return {}
        stmt = stmt.where(PricingRule.item_id.in_(item_ids))
    rows = db.execute(stmt).scalars().all()
    by_item: dict[int, PricingRule] = {}
    for rule in rows:
        if rule.item_id is not None and rule.item_id not in by_item:
            by_item[rule.item_id] = rule
    return by_item


def next_rule_version(db: Session, pack_id: int, rule_key: str) -> int:
    current = db.execute(
        select(func.max(PricingRule.version)).where(
            PricingRule.pack_id == pack_id,
            PricingRule.rule_key == rule_key,
        )
    ).scalar()
    return (current or 0) + 1


def create_unit_price_rule(
    db: Session,
    *,
    pack_id: int,
    item: Item,
    price_paise: int,
    source: str,
    effective_from: datetime | None = None,
    ticket_id: int | None = None,
    agent_action_id: int | None = None,
) -> tuple[PricingRule | None, PricingRule]:
    ts = effective_from or utcnow()
    key = item_price_rule_key(item.id)
    prev = get_current_unit_price_rule(db, pack_id, item.id)
    if prev is not None:
        prev.effective_to = ts

    version = next_rule_version(db, pack_id, key)
    rule = PricingRule(
        pack_id=pack_id,
        rule_key=key,
        rule_type="unit_price",
        version=version,
        item_id=item.id,
        label=f"{item.name} unit price",
        params_json={"unit_price_paise": price_paise, "unit": item.unit},
        source=source,
        effective_from=ts,
        effective_to=None,
        ticket_id=ticket_id,
        agent_action_id=agent_action_id,
    )
    db.add(rule)
    db.flush()
    return prev, rule


def ticket_matches_price_change(
    ticket: WorkTicket | None, item_id: int, price_paise: int
) -> bool:
    if ticket is None:
        return False
    if ticket.target_rule_type != "unit_price":
        return False
    if ticket.target_item_id != item_id:
        return False
    approved = ticket.approved_params_json or {}
    return approved.get("unit_price_paise") == price_paise


def serialize_rule(rule: PricingRule) -> dict[str, Any]:
    from app.models.catalog import iso_utc

    return {
        "id": rule.id,
        "rule_key": rule.rule_key,
        "rule_type": rule.rule_type,
        "version": rule.version,
        "item_id": rule.item_id,
        "label": rule.label,
        "unit_price_paise": (rule.params_json or {}).get("unit_price_paise"),
        "params": rule.params_json,
        "source": rule.source,
        "effective_from": iso_utc(rule.effective_from),
        "effective_to": iso_utc(rule.effective_to),
        "is_current": rule.effective_to is None,
        "ticket_id": rule.ticket_id,
        "agent_action_id": rule.agent_action_id,
    }
