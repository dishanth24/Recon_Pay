import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.engine.money import line_subtotal_paise, parse_quantity_to_milli
from app.models.catalog import Item, iso_utc, utcnow
from app.models.order import Customer, Order, OrderItem, OrderPayment
from app.schemas.api import (
    CartLineInput,
    CheckoutSavedCartRequest,
    CustomerCreateRequest,
    DirectOrderRequest,
    SaveCartRequest,
)
from app.services.audit_log import record_audit_log
from app.services.cart_signing import (
    build_signed_cart_expiry,
    sign_cart_payload,
    verify_cart_token,
)
from app.services.rules import (
    get_active_pack,
    get_current_unit_price_rules_by_item,
)

router = APIRouter(prefix="/api/v1", tags=["shop"])


def _next_order_number(db: Session, pack_id: int) -> str:
    count = db.execute(
        select(func.count(Order.id)).where(Order.pack_id == pack_id)
    ).scalar() or 0
    return f"ORD-{count + 1:04d}-{secrets.token_hex(2).upper()}"


def _price_lines_from_live_rules(
    db: Session, pack_id: int, lines: list[CartLineInput]
) -> list[dict[str, Any]]:
    item_ids = list({raw.item_id for raw in lines})
    items_by_id = (
        {
            item.id: item
            for item in db.execute(
                select(Item).where(
                    Item.id.in_(item_ids),
                    Item.pack_id == pack_id,
                    Item.active.is_(True),
                )
            ).scalars().all()
        }
        if item_ids
        else {}
    )
    rules_by_item = get_current_unit_price_rules_by_item(db, pack_id, item_ids)

    priced: list[dict[str, Any]] = []
    for raw in lines:
        try:
            qty_milli = parse_quantity_to_milli(raw.quantity)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        item = items_by_id.get(raw.item_id)
        if item is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product ID {raw.item_id} is not available.",
            )

        rule = rules_by_item.get(item.id)
        if rule is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"No active price rule found for {item.name}.",
            )

        unit_price_paise = int((rule.params_json or {})["unit_price_paise"])
        subtotal = line_subtotal_paise(unit_price_paise, qty_milli)
        priced.append(
            {
                "item_id": item.id,
                "item_name": item.name,
                "unit": item.unit,
                "quantity_milli": qty_milli,
                "unit_price_paise": unit_price_paise,
                "line_subtotal_paise": subtotal,
                "applied_price_rule_id": rule.id,
            }
        )
    return priced


def _create_order_from_priced_lines(
    db: Session,
    *,
    pack_id: int,
    customer: Customer,
    priced_lines: list[dict[str, Any]],
    pricing_snapshot_at: datetime,
    placed_at: datetime,
    saved_cart_jti: str | None = None,
) -> dict[str, Any]:
    subtotal_paise = sum(line["line_subtotal_paise"] for line in priced_lines)
    order_number = _next_order_number(db, pack_id)
    pay_ref = f"PAY-{secrets.token_hex(6).upper()}"

    order = Order(
        pack_id=pack_id,
        order_number=order_number,
        customer_id=customer.id,
        status="completed",
        payment_reference=pay_ref,
        saved_cart_jti=saved_cart_jti,
        pricing_snapshot_at=pricing_snapshot_at,
        placed_at=placed_at,
        subtotal_paise=subtotal_paise,
        discount_paise=0,
        fee_paise=0,
        tax_paise=0,
        total_charged_paise=subtotal_paise,
        paid_paise=subtotal_paise,
        fees_are_taxed_snapshot=False,
        adjustments_json=[],
        applied_rules_json={
            "unit_price_rule_ids": [
                line["applied_price_rule_id"] for line in priced_lines
            ],
            "from_saved_cart": saved_cart_jti is not None,
        },
    )
    db.add(order)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This saved cart has already been checked out.",
        ) from exc

    created_items: list[dict[str, Any]] = []
    for line in priced_lines:
        oi = OrderItem(
            order_id=order.id,
            item_id=line["item_id"],
            item_name_snapshot=line["item_name"],
            unit_snapshot=line["unit"],
            quantity_milli=line["quantity_milli"],
            unit_price_paise=line["unit_price_paise"],
            line_subtotal_paise=line["line_subtotal_paise"],
            line_discount_paise=0,
            applied_price_rule_id=line["applied_price_rule_id"],
            created_at=placed_at,
        )
        db.add(oi)
        created_items.append(
            {
                "item_id": line["item_id"],
                "item_name": line["item_name"],
                "unit": line["unit"],
                "quantity_milli": line["quantity_milli"],
                "unit_price_paise": line["unit_price_paise"],
                "line_subtotal_paise": line["line_subtotal_paise"],
                "applied_price_rule_id": line["applied_price_rule_id"],
            }
        )

    db.add(
        OrderPayment(
            order_id=order.id,
            payment_reference=pay_ref,
            payment_purpose="order_settlement",
            amount_paise=subtotal_paise,
            status="captured",
            paid_at=placed_at,
        )
    )
    record_audit_log(
        db,
        action="order.placed",
        entity_type="order",
        entity_id=order.id,
        actor_type="customer",
        actor_label="shop_customer",
        pack_id=pack_id,
        payload={
            "order_number": order_number,
            "total_paise": subtotal_paise,
            "from_saved_cart": saved_cart_jti is not None,
        },
    )
    db.commit()

    return {
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "total_charged_paise": order.total_charged_paise,
        "paid_paise": order.paid_paise,
        "pricing_snapshot_at": iso_utc(order.pricing_snapshot_at),
        "placed_at": iso_utc(order.placed_at),
        "from_saved_cart": saved_cart_jti is not None,
        "items": created_items,
        "me_path": f"/me/{customer.public_token}",
    }


@router.get("/shop/catalog")
def get_shop_catalog(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    items = db.execute(
        select(Item)
        .where(Item.pack_id == pack.id, Item.active.is_(True))
        .order_by(Item.id)
    ).scalars().all()
    rules_by_item = get_current_unit_price_rules_by_item(db, pack.id)

    catalog: list[dict[str, Any]] = []
    for item in items:
        rule = rules_by_item.get(item.id)
        if rule is None:
            continue
        catalog.append(
            {
                "id": item.id,
                "code": item.code,
                "name": item.name,
                "category": item.category or "Grocery",
                "unit": item.unit,
                "unit_price_paise": int((rule.params_json or {})["unit_price_paise"]),
                "rule_id": rule.id,
                "rule_source": rule.source,
            }
        )

    categories = sorted({entry["category"] for entry in catalog})
    return {
        "pack": {
            "slug": pack.slug,
            "name": pack.name,
            "currency": "INR",
            "categories": categories,
            "tax_rate_bps": int(pack.config_json.get("default_tax_rate_bps", 0)),
            "fees_are_taxed": bool(pack.config_json.get("fees_are_taxed", False)),
            "labels": pack.config_json.get("labels", {}),
        },
        "items": catalog,
    }


@router.post("/customers", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    name = payload.display_name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Display name cannot be empty.",
        )
    pack = get_active_pack(db)
    token = f"tok_{secrets.token_urlsafe(18)}"
    customer = Customer(
        pack_id=pack.id,
        public_token=token,
        display_name=name,
        wallet_balance_paise=0,
    )
    db.add(customer)
    db.flush()
    record_audit_log(
        db,
        action="customer.created",
        entity_type="customer",
        entity_id=customer.id,
        actor_type="customer",
        actor_label="shop_signup",
        pack_id=pack.id,
        payload={"has_display_name": True},
    )
    db.commit()
    return {
        "display_name": customer.display_name,
        "public_token": customer.public_token,
        "me_path": f"/me/{customer.public_token}",
    }


@router.get("/customers/{public_token}")
def check_customer_session(
    public_token: str, db: Session = Depends(get_db)
) -> dict[str, Any]:
    token = public_token.strip()
    pack = get_active_pack(db)
    customer = db.execute(
        select(Customer).where(
            Customer.public_token == token,
            Customer.pack_id == pack.id,
        )
    ).scalar_one_or_none()
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer session was reset. Please enter your name again.",
        )
    return {
        "valid": True,
        "display_name": customer.display_name,
        "public_token": customer.public_token,
        "me_path": f"/me/{customer.public_token}",
    }


@router.post("/shop/carts", status_code=status.HTTP_201_CREATED)
def save_signed_cart(
    payload: SaveCartRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    priced_lines = _price_lines_from_live_rules(db, pack.id, payload.items)
    snapshot_now = datetime.now(timezone.utc).replace(tzinfo=None)
    expires_at = build_signed_cart_expiry(snapshot_now)
    jti = uuid.uuid4().hex
    subtotal_paise = sum(line["line_subtotal_paise"] for line in priced_lines)

    cart_payload = {
        "v": 1,
        "jti": jti,
        "pack_slug": pack.slug,
        "pricing_snapshot_at": iso_utc(snapshot_now),
        "expires_at": expires_at,
        "subtotal_paise": subtotal_paise,
        "items": priced_lines,
    }
    cart_token = sign_cart_payload(cart_payload)

    record_audit_log(
        db,
        action="cart.saved",
        entity_type="saved_cart",
        entity_id=jti,
        actor_type="customer",
        actor_label="shop_customer",
        pack_id=pack.id,
        payload={"subtotal_paise": subtotal_paise, "line_count": len(priced_lines)},
    )
    db.commit()

    return {
        "cart_token": cart_token,
        "pricing_snapshot_at": cart_payload["pricing_snapshot_at"],
        "expires_at": expires_at,
        "subtotal_paise": subtotal_paise,
        "items": priced_lines,
    }


@router.post("/shop/carts/checkout", status_code=status.HTTP_201_CREATED)
def checkout_saved_cart(
    payload: CheckoutSavedCartRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    try:
        verified = verify_cart_token(payload.cart_token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    pack = get_active_pack(db)
    if verified["pack_slug"] != pack.slug:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Saved cart does not belong to the active store pack.",
        )

    customer = db.execute(
        select(Customer).where(
            Customer.public_token == payload.customer_token.strip(),
            Customer.pack_id == pack.id,
        )
    ).scalar_one_or_none()
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer session not found. Please enter your display name again.",
        )

    existing_order = db.execute(
        select(Order).where(Order.saved_cart_jti == verified["jti"])
    ).scalar_one_or_none()
    if existing_order is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This saved cart has already been checked out.",
        )

    snap_dt = datetime.fromisoformat(
        verified["pricing_snapshot_at"].replace("Z", "+00:00")
    ).astimezone(timezone.utc).replace(tzinfo=None)
    placed_at = utcnow()

    return _create_order_from_priced_lines(
        db,
        pack_id=pack.id,
        customer=customer,
        priced_lines=verified["items"],
        pricing_snapshot_at=snap_dt,
        placed_at=placed_at,
        saved_cart_jti=verified["jti"],
    )


@router.post("/orders", status_code=status.HTTP_201_CREATED)
def place_direct_order(
    payload: DirectOrderRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    customer = db.execute(
        select(Customer).where(
            Customer.public_token == payload.customer_token.strip(),
            Customer.pack_id == pack.id,
        )
    ).scalar_one_or_none()
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer session not found. Please enter your display name again.",
        )

    priced_lines = _price_lines_from_live_rules(db, pack.id, payload.items)
    now = utcnow()
    return _create_order_from_priced_lines(
        db,
        pack_id=pack.id,
        customer=customer,
        priced_lines=priced_lines,
        pricing_snapshot_at=now,
        placed_at=now,
    )
