import base64
import json
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.config import get_settings
from app.db import Base, build_engine, get_db
from app.main import app
from app.models.catalog import AgentAction, DomainPack, Item
from app.models.incident import Incident, RefundPayout
from app.models.order import Customer, Order, OrderItem
from app.services.seed import seed_grocery_if_empty

PIN = "7391"
PIN_HEADERS = {"X-Manager-Pin": PIN}


@pytest.fixture()
def env_client(tmp_path, monkeypatch) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    monkeypatch.setenv("MANAGER_PIN", PIN)
    monkeypatch.setenv("CART_SIGNING_SECRET", "test-cart-secret-very-strong-key")
    get_settings.cache_clear()

    db_file = tmp_path / "test_step2.db"
    eng = build_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autocommit=False, autoflush=False, class_=Session)

    with TestSession() as db:
        seed_grocery_if_empty(db)

    def _override_get_db():
        with TestSession() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, TestSession

    app.dependency_overrides.clear()
    eng.dispose()
    get_settings.cache_clear()


def test_schema_has_15_tables_and_seed_is_idempotent(env_client) -> None:
    _client, TestSession = env_client
    with TestSession() as db:
        tables = set(inspect(db.bind).get_table_names())
        expected = {
            "domain_packs",
            "items",
            "pricing_rules",
            "work_tickets",
            "agent_actions",
            "customers",
            "orders",
            "order_items",
            "order_payments",
            "incidents",
            "refund_plans",
            "refund_plan_lines",
            "refund_payouts",
            "audit_logs",
            "ai_cache",
        }
        assert expected == tables

        # Re-running seed must not duplicate anything.
        seed_grocery_if_empty(db)
        items = db.execute(select(Item)).scalars().all()
        assert {"Tomato", "Premium Tea", "Rice"}.issubset({i.name for i in items})
        assert len(items) == 120
        assert {i.category for i in items} == {
            "Grocery",
            "Electronics",
            "Restaurant",
            "Pharmacy",
            "Fashion",
            "Home",
        }
        orders = db.execute(select(Order)).scalars().all()
        assert len(orders) == 7


def test_db_safety_constraints_enforced(env_client) -> None:
    _client, TestSession = env_client
    with TestSession() as db:
        pack = db.execute(select(DomainPack)).scalar_one()
        action = db.execute(
            select(AgentAction).where(AgentAction.action_code == "ACT-001")
        ).scalar_one()
        cust = db.execute(select(Customer)).scalars().first()
        order = db.execute(select(Order)).scalars().first()
        oi = db.execute(select(OrderItem).where(OrderItem.order_id == order.id)).scalars().first()

        # 1. One incident per agent action.
        inc1 = Incident(
            pack_id=pack.id,
            incident_code="INC-1",
            agent_action_id=action.id,
            complaint_text="Overcharged on tomatoes",
        )
        db.add(inc1)
        db.commit()

        inc2 = Incident(
            pack_id=pack.id,
            incident_code="INC-2",
            agent_action_id=action.id,
            complaint_text="Duplicate complaint",
        )
        db.add(inc2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # 2. Rule 14: reconpay_executor MUST have non-null agent_action_id.
        bad_payout = RefundPayout(
            pack_id=pack.id,
            incident_id=inc1.id,
            agent_action_id=None,
            order_id=order.id,
            order_item_id=oi.id,
            customer_id=cust.id,
            dedup_key=f"item:{oi.id}",
            source="reconpay_executor",
            amount_paise=4000,
        )
        db.add(bad_payout)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # 3. Cross-incident duplicate refund for same (agent_action_id, dedup_key) blocked.
        inc3 = Incident(
            pack_id=pack.id,
            incident_code="INC-3",
            agent_action_id=None,
            complaint_text="Another incident",
        )
        db.add(inc3)
        db.flush()

        p1 = RefundPayout(
            pack_id=pack.id,
            incident_id=inc1.id,
            agent_action_id=action.id,
            order_id=order.id,
            order_item_id=oi.id,
            customer_id=cust.id,
            dedup_key=f"item:{oi.id}",
            source="reconpay_executor",
            amount_paise=4000,
        )
        db.add(p1)
        db.commit()

        p2 = RefundPayout(
            pack_id=pack.id,
            incident_id=inc3.id,
            agent_action_id=action.id,
            order_id=order.id,
            order_item_id=oi.id,
            customer_id=cust.id,
            dedup_key=f"item:{oi.id}",
            source="reconpay_executor",
            amount_paise=4000,
        )
        db.add(p2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_saved_cart_flow_and_tampering_rejected(env_client) -> None:
    client, _ = env_client
    cat = client.get("/api/v1/shop/catalog").json()
    tomato = next(i for i in cat["items"] if i["name"] == "Tomato")
    assert tomato["unit_price_paise"] == 10000

    cust = client.post("/api/v1/customers", json={"display_name": "Meera"}).json()
    token = cust["public_token"]

    # Simulate agent raising Tomato 100 -> 140.
    sim = client.post(
        "/api/v1/control/agent-actions/simulate",
        headers=PIN_HEADERS,
        json={
            "target_item_id": tomato["id"],
            "wrong_price_rs": "140",
            "claimed_approved": True,
        },
    )
    assert sim.status_code == 201
    action_id = sim.json()["id"]

    # Customer saves cart while price is 140 (decimal 1.5 kg = 21000 paise).
    saved = client.post(
        "/api/v1/shop/carts",
        json={"items": [{"item_id": tomato["id"], "quantity": "1.5"}]},
    )
    assert saved.status_code == 201
    cart_token = saved.json()["cart_token"]
    assert saved.json()["subtotal_paise"] == 21000

    # Rollback price 140 -> 100.
    rb = client.post(
        f"/api/v1/control/agent-actions/{action_id}/rollback",
        headers=PIN_HEADERS,
    )
    assert rb.status_code == 200
    assert rb.json()["restored_price_paise"] == 10000

    # Tamper payload (change price from 14000 to 10000 without valid signature).
    encoded, sig = cart_token.split(".")
    pad = "=" * (-len(encoded) % 4)
    decoded = json.loads(base64.urlsafe_b64decode((encoded + pad).encode()).decode())
    decoded["items"][0]["unit_price_paise"] = 10000
    decoded["items"][0]["line_subtotal_paise"] = 15000
    decoded["subtotal_paise"] = 15000
    tampered_encoded = (
        base64.urlsafe_b64encode(
            json.dumps(decoded, sort_keys=True, separators=(",", ":")).encode()
        )
        .rstrip(b"=")
        .decode()
    )
    tampered_token = f"{tampered_encoded}.{sig}"
    bad_res = client.post(
        "/api/v1/shop/carts/checkout",
        json={"customer_token": token, "cart_token": tampered_token},
    )
    assert bad_res.status_code == 400

    # Tamper signature byte.
    flipped = ("A" if sig[0] != "A" else "B") + sig[1:]
    bad_sig = client.post(
        "/api/v1/shop/carts/checkout",
        json={"customer_token": token, "cart_token": f"{encoded}.{flipped}"},
    )
    assert bad_sig.status_code == 400

    # Reject browser-supplied price / pricing_snapshot_at on both endpoints.
    assert (
        client.post(
            "/api/v1/shop/carts/checkout",
            json={
                "customer_token": token,
                "cart_token": cart_token,
                "pricing_snapshot_at": "2026-01-01T00:00:00Z",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/orders",
            json={
                "customer_token": token,
                "items": [{"item_id": tomato["id"], "quantity": "1"}],
                "unit_price_paise": 100,
            },
        ).status_code
        == 422
    )

    # Valid saved cart checkout AFTER rollback records locked 140/kg (21000 paise)!
    ok = client.post(
        "/api/v1/shop/carts/checkout",
        json={"customer_token": token, "cart_token": cart_token},
    )
    assert ok.status_code == 201
    order = ok.json()
    assert order["from_saved_cart"] is True
    assert order["paid_paise"] == 21000
    assert order["items"][0]["unit_price_paise"] == 14000

    # Replay same saved cart twice must fail with 409.
    replay = client.post(
        "/api/v1/shop/carts/checkout",
        json={"customer_token": token, "cart_token": cart_token},
    )
    assert replay.status_code == 409


def test_wrong_and_missing_pin_rejected_on_protected_routes(env_client) -> None:
    client, _ = env_client
    protected = [
        ("GET", "/api/v1/control/state", None),
        ("GET", "/api/v1/orders", None),
        ("POST", "/api/v1/demo/reset", None),
        ("POST", "/api/v1/control/items", {"name": "Onions", "unit": "kg", "initial_price_rs": "40"}),
        ("POST", "/api/v1/orders/1/cancel", None),
    ]
    for method, url, body in protected:
        r_missing = client.request(method, url, json=body)
        assert r_missing.status_code == 401, f"{method} {url} allowed missing PIN"
        r_wrong = client.request(method, url, json=body, headers={"X-Manager-Pin": "0000"})
        assert r_wrong.status_code == 401, f"{method} {url} allowed wrong PIN"


def test_invalid_inputs_and_control_actions(env_client) -> None:
    client, _ = env_client
    cat = client.get("/api/v1/shop/catalog").json()
    tomato_id = cat["items"][0]["id"]
    cust_token = client.post("/api/v1/customers", json={"display_name": "Kiran"}).json()["public_token"]

    # Bad quantities
    for bad_qty in ["", "abc", "0", "-2"]:
        res = client.post(
            "/api/v1/orders",
            json={"customer_token": cust_token, "items": [{"item_id": tomato_id, "quantity": bad_qty}]},
        )
        assert res.status_code == 422

    # Bad item price
    for bad_price in ["", "ten", "0", "-50"]:
        res = client.post(
            "/api/v1/control/items",
            headers=PIN_HEADERS,
            json={"name": "Potato", "unit": "kg", "initial_price_rs": bad_price},
        )
        assert res.status_code == 422

    # Create valid custom item (not in seeded 120), verify it appears in /shop catalog!
    created = client.post(
        "/api/v1/control/items",
        headers=PIN_HEADERS,
        json={"name": "Dragonfruit", "category": "Grocery", "unit": "kg", "initial_price_rs": "220"},
    )
    assert created.status_code == 201
    potato_id = created.json()["id"]
    shop_names = {i["name"] for i in client.get("/api/v1/shop/catalog").json()["items"]}
    assert "Dragonfruit" in shop_names

    tkt = client.post(
        "/api/v1/control/tickets",
        headers=PIN_HEADERS,
        json={
            "title": "Potato to Rs 45",
            "body": "Approved market rate.",
            "target_item_id": potato_id,
            "approved_price_rs": "45",
        },
    )
    assert tkt.status_code == 201
    tkt_id = tkt.json()["id"]

    # Mismatched price against ticket is rejected.
    mismatch = client.post(
        "/api/v1/control/rules/price-change",
        headers=PIN_HEADERS,
        json={"item_id": potato_id, "new_price_rs": "55", "ticket_id": tkt_id},
    )
    assert mismatch.status_code == 400

    # Exact matching ticket succeeds.
    ok_change = client.post(
        "/api/v1/control/rules/price-change",
        headers=PIN_HEADERS,
        json={"item_id": potato_id, "new_price_rs": "45", "ticket_id": tkt_id},
    )
    assert ok_change.status_code == 201

    # Reset demo restores clean seed.
    rst = client.post("/api/v1/demo/reset", headers=PIN_HEADERS)
    assert rst.status_code == 200
    assert len(client.get("/api/v1/orders", headers=PIN_HEADERS).json()["orders"]) == 7


def test_deleted_customer_token_rejected_after_reset_demo(env_client) -> None:
    client, _ = env_client
    cat = client.get("/api/v1/shop/catalog").json()
    tomato_id = cat["items"][0]["id"]

    cust = client.post("/api/v1/customers", json={"display_name": "Rohan"}).json()
    tok = cust["public_token"]
    assert client.get(f"/api/v1/customers/{tok}").status_code == 200

    saved = client.post(
        "/api/v1/shop/carts",
        json={"items": [{"item_id": tomato_id, "quantity": "1"}]},
    ).json()

    # Reset wipes customers.
    assert client.post("/api/v1/demo/reset", headers=PIN_HEADERS).status_code == 200

    # Stale token must return 404 everywhere.
    assert client.get(f"/api/v1/customers/{tok}").status_code == 404
    assert client.get(f"/api/v1/me/{tok}").status_code == 404
    assert (
        client.post(
            "/api/v1/orders",
            json={"customer_token": tok, "items": [{"item_id": tomato_id, "quantity": "1"}]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/shop/carts/checkout",
            json={"customer_token": tok, "cart_token": saved["cart_token"]},
        ).status_code
        == 404
    )
