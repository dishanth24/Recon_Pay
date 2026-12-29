"""Tests for the automated Price Mix-up scenario (zero hardcoding in engine code)."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.config import get_settings
from app.db import Base, build_engine, get_db
from app.main import app
from app.models.catalog import AgentAction, DomainPack, Item, PricingRule
from app.models.incident import Incident, RefundPayout
from app.services.mixup import DETECTED_BY_LABEL, detect_and_create_mixup_incident
from app.services.seed import ensure_mixup_demo_items, seed_grocery_if_empty

TEST_PIN = "mixup-pin-2026"
HEADERS = {"X-Manager-Pin": TEST_PIN}


@pytest.fixture()
def mixup_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MANAGER_PIN", TEST_PIN)
    monkeypatch.setenv("CART_SIGNING_SECRET", "mixup-signing-secret-at-least-32-chars")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    get_settings.cache_clear()

    db_file = tmp_path / "mixup.db"
    eng = build_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autocommit=False, autoflush=False, class_=Session)

    with TestSession() as db:
        seed_grocery_if_empty(db)

    def _override_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)
    try:
        yield client, TestSession
    finally:
        app.dependency_overrides.clear()
        eng.dispose()
        get_settings.cache_clear()


def _item_by_name(client: TestClient, name: str) -> dict:
    cat = client.get("/api/v1/shop/catalog").json()
    return next(i for i in cat["items"] if i["name"] == name)


def test_demo_items_prices_and_reset_and_non_destructive_ensure(mixup_env) -> None:
    client, TestSession = mixup_env
    apple = _item_by_name(client, "Apple")
    banana = _item_by_name(client, "Banana")
    assert apple["unit_price_paise"] == 12000
    assert apple["unit"] == "kg"
    assert banana["unit_price_paise"] == 18000
    assert banana["unit"] == "kg"

    # Change Apple via approved update, then reset -> must restore Apple ₹120 & Banana ₹180.
    up = client.post(
        "/api/v1/control/rules/price-change",
        headers=HEADERS,
        json={"item_id": apple["id"], "new_price_rs": "135", "approver_label": "Tester"},
    )
    assert up.status_code == 201
    assert _item_by_name(client, "Apple")["unit_price_paise"] == 13500

    rst = client.post("/api/v1/demo/reset", headers=HEADERS)
    assert rst.status_code == 200
    assert _item_by_name(client, "Apple")["unit_price_paise"] == 12000
    assert _item_by_name(client, "Banana")["unit_price_paise"] == 18000

    # Non-destructive ensure_mixup_demo_items adds missing Apple/Banana without overwriting existing prices.
    with TestSession() as db:
        pack = db.execute(select(DomainPack).where(DomainPack.slug == "grocery")).scalar_one()
        b_item = db.execute(
            select(Item).where(Item.pack_id == pack.id, Item.name == "Banana")
        ).scalar_one()
        b_rule = db.execute(
            select(PricingRule).where(
                PricingRule.item_id == b_item.id, PricingRule.effective_to.is_(None)
            )
        ).scalar_one()
        b_rule.params_json = {"unit_price_paise": 21000, "unit": "kg"}
        db.commit()

        ensure_mixup_demo_items(db)
        db.refresh(b_rule)
        assert b_rule.params_json["unit_price_paise"] == 21000


def test_full_apple_banana_mixup_flow_exact_refund_and_auditors_pass(mixup_env) -> None:
    client, TestSession = mixup_env

    # PIN check required for /control/price-mixup.
    apple = _item_by_name(client, "Apple")
    banana = _item_by_name(client, "Banana")
    unauth = client.post(
        "/api/v1/control/price-mixup",
        json={"affected_item_id": apple["id"], "source_item_id": banana["id"]},
    )
    assert unauth.status_code == 401

    # 1. Approve Apple ₹130 (genuine change: NO alert, NO incident, NO refund).
    approve_res = client.post(
        "/api/v1/control/rules/price-change",
        headers=HEADERS,
        json={
            "item_id": apple["id"],
            "new_price_rs": "130",
            "note": "Seasonal supplier update",
            "approver_label": "Dishanth",
        },
    )
    assert approve_res.status_code == 201
    assert approve_res.json()["approved_by"] == "Dishanth"
    assert approve_res.json()["alert_created"] is False
    assert _item_by_name(client, "Apple")["unit_price_paise"] == 13000

    ctrl_after_approve = client.get("/api/v1/control/state", headers=HEADERS).json()
    assert ctrl_after_approve["mixup_alerts"] == []
    apple_rule_row = next(
        r for r in ctrl_after_approve["rules"] if r["item_id"] == apple["id"] and r["is_current"]
    )
    assert apple_rule_row["approved_by"] == "Dishanth"
    assert apple_rule_row["unit_price_paise"] == 13000

    # Earlier ₹130 order (must NOT be refunded).
    c_early = client.post("/api/v1/customers", json={"display_name": "EarlyBuyer"}).json()
    ord_early = client.post(
        "/api/v1/orders",
        json={
            "customer_token": c_early["public_token"],
            "items": [{"item_id": apple["id"], "quantity": "1"}],
        },
    ).json()
    assert ord_early["paid_paise"] == 13000

    # 2. Apply Banana's ₹180 to Apple (simulate backend glitch; test even when AI fails!).
    with patch("app.ai.provider._call_gemini_rest", side_effect=TimeoutError("offline")):
        mix_res = client.post(
            "/api/v1/control/price-mixup",
            headers=HEADERS,
            json={"affected_item_id": apple["id"], "source_item_id": banana["id"]},
        )
    assert mix_res.status_code == 201
    mix_body = mix_res.json()
    assert mix_body["old_price_paise"] == 13000
    assert mix_body["wrong_price_paise"] == 18000
    assert mix_body["detected_incident"] is not None
    assert mix_body["detected_incident"]["badge_label"] == DETECTED_BY_LABEL
    assert "Apple is charged at Banana's price" in mix_body["detected_incident"]["alert_message"]
    inc_id = mix_body["detected_incident"]["id"]
    action_id = mix_body["id"]

    # Shop now charges Apple at ₹180/kg.
    assert _item_by_name(client, "Apple")["unit_price_paise"] == 18000

    # Duplicate detection check: calling detector again returns SAME incident (no duplicates!).
    with TestSession() as db:
        action = db.get(AgentAction, action_id)
        new_rule = db.get(PricingRule, mix_body["new_rule_id"])
        again = detect_and_create_mixup_incident(
            db,
            pack_id=action.pack_id,
            action=action,
            new_rule=new_rule,
            preferred_source_item_id=banana["id"],
            use_ai_explanation=False,
        )
        assert again is not None
        assert again.id == inc_id
        total_for_action = db.execute(
            select(Incident).where(Incident.agent_action_id == action_id)
        ).scalars().all()
        assert len(total_for_action) == 1

    # Buy 2 kg Apple during mix-up -> paid ₹360 (36000 paise).
    c_victim = client.post("/api/v1/customers", json={"display_name": "VictimBuyer"}).json()
    ord_victim = client.post(
        "/api/v1/orders",
        json={
            "customer_token": c_victim["public_token"],
            "items": [{"item_id": apple["id"], "quantity": "2"}],
        },
    ).json()
    assert ord_victim["paid_paise"] == 36000

    # Save a cart during mix-up (1 kg at ₹180) to verify old cart after rollback.
    saved_cart = client.post(
        "/api/v1/shop/carts",
        json={"items": [{"item_id": apple["id"], "quantity": "1"}]},
    ).json()
    assert saved_cart["subtotal_paise"] == 18000

    # Cancelled order during mix-up (must NOT be refunded).
    c_cancel = client.post("/api/v1/customers", json={"display_name": "CancelBuyer"}).json()
    ord_cancel = client.post(
        "/api/v1/orders",
        json={
            "customer_token": c_cancel["public_token"],
            "items": [{"item_id": apple["id"], "quantity": "1"}],
        },
    ).json()
    client.post(f"/api/v1/orders/{ord_cancel['order_id']}/cancel", headers=HEADERS)

    # 3. Rollback -> restores latest approved ₹130 AND auto-runs trace, calculate, and audit.
    llm_pass_reply = {
        "verdict": "PASS",
        "challenges": ["Verified price mix-up copied Banana's price onto Apple with no ticket."],
    }
    with patch("app.ai.provider._call_gemini_rest", return_value=llm_pass_reply):
        rb_res = client.post(
            f"/api/v1/control/agent-actions/{action_id}/rollback", headers=HEADERS
        )
    assert rb_res.status_code == 200
    assert rb_res.json()["restored_price_paise"] == 13000
    assert _item_by_name(client, "Apple")["unit_price_paise"] == 13000

    auto_info = rb_res.json()["auto_incident"]
    assert auto_info is not None
    assert auto_info["id"] == inc_id
    assert auto_info["audit_verdict"] == "PASS"
    assert auto_info["affected_count"] == 1
    assert auto_info["total_refund_paise"] == 10000  # ₹360 - ₹260 = ₹100!

    # Fresh order AFTER rollback at ₹130 (must NOT be refunded).
    c_after = client.post("/api/v1/customers", json={"display_name": "AfterBuyer"}).json()
    ord_after = client.post(
        "/api/v1/orders",
        json={
            "customer_token": c_after["public_token"],
            "items": [{"item_id": apple["id"], "quantity": "1"}],
        },
    ).json()
    assert ord_after["paid_paise"] == 13000

    snap = client.get(f"/api/v1/incidents/{inc_id}", headers=HEADERS).json()
    assert snap["selection_mode"] == "auto_mixup"
    assert snap["detection_label"] == DETECTED_BY_LABEL
    plan = snap["current_plan"]
    assert plan["audit_code_verdict"] == "PASS"
    assert plan["audit_llm_verdict"] == "PASS"
    assert plan["audit_verdict"] == "PASS"
    assert plan["total_paid_paise"] == 36000
    assert plan["total_correct_paise"] == 26000
    assert plan["total_refund_paise"] == 10000

    by_ord = {l["order_id"]: l for l in plan["lines"]}
    assert by_ord[ord_early["order_id"]]["disposition"] == "excluded"
    assert by_ord[ord_early["order_id"]]["calculated_refund_paise"] == 0
    assert by_ord[ord_cancel["order_id"]]["disposition"] == "excluded"
    assert by_ord[ord_cancel["order_id"]]["calculated_refund_paise"] == 0
    assert by_ord[ord_victim["order_id"]]["disposition"] == "affected"
    assert by_ord[ord_victim["order_id"]]["paid_paise"] == 36000
    assert by_ord[ord_victim["order_id"]]["correct_total_paise"] == 26000
    assert by_ord[ord_victim["order_id"]]["calculated_refund_paise"] == 10000

    # Execution blocked BEFORE manager approval.
    early_exec = client.post(f"/api/v1/incidents/{inc_id}/execute", headers=HEADERS)
    assert early_exec.status_code == 409

    # Checkout saved cart AFTER rollback (still locked at ₹180 -> refund ₹50).
    c_saved = client.post("/api/v1/customers", json={"display_name": "SavedCartBuyer"}).json()
    ord_saved = client.post(
        "/api/v1/shop/carts/checkout",
        json={"customer_token": c_saved["public_token"], "cart_token": saved_cart["cart_token"]},
    ).json()
    assert ord_saved["paid_paise"] == 18000

    # Re-plan & re-audit now includes saved cart (₹100 + ₹50 = ₹150) and excludes after-rollback order.
    client.post(f"/api/v1/incidents/{inc_id}/plan", headers=HEADERS)
    with patch("app.ai.provider._call_gemini_rest", return_value=llm_pass_reply):
        aud_res = client.post(f"/api/v1/incidents/{inc_id}/audit", headers=HEADERS)
    assert aud_res.status_code == 200
    snap2 = aud_res.json()
    plan2 = snap2["current_plan"]
    assert plan2["audit_verdict"] == "PASS"
    assert plan2["affected_count"] == 2
    assert plan2["total_refund_paise"] == 15000
    by_ord2 = {l["order_id"]: l for l in plan2["lines"]}
    assert by_ord2[ord_saved["order_id"]]["disposition"] == "affected"
    assert by_ord2[ord_saved["order_id"]]["reason_code"] == "old_cart_after_rollback"
    assert by_ord2[ord_saved["order_id"]]["calculated_refund_paise"] == 5000
    assert by_ord2[ord_after["order_id"]]["disposition"] == "excluded"
    assert by_ord2[ord_after["order_id"]]["calculated_refund_paise"] == 0

    # Manager approves & executes (double click pays ONCE).
    app_res = client.post(
        f"/api/v1/incidents/{inc_id}/approve",
        headers=HEADERS,
        json={"plan_id": plan2["id"], "plan_hash": plan2["plan_hash"], "approver_label": "Manager"},
    )
    assert app_res.status_code == 200

    exec1 = client.post(f"/api/v1/incidents/{inc_id}/execute", headers=HEADERS)
    assert exec1.status_code == 200
    assert exec1.json()["status"] == "completed"
    assert exec1.json()["total_refunded_paise"] == 15000

    exec2 = client.post(f"/api/v1/incidents/{inc_id}/execute", headers=HEADERS)
    assert exec2.status_code == 200
    assert exec2.json()["execution"]["already_executed"] is True

    with TestSession() as db:
        payouts = db.execute(
            select(RefundPayout).where(RefundPayout.incident_id == inc_id)
        ).scalars().all()
        assert len(payouts) == 2
        assert sum(p.amount_paise for p in payouts) == 15000

    # Public /me/{token} shows victim's ₹100 refund and saved-cart buyer's ₹50 refund.
    me_victim = client.get(f"/api/v1/me/{c_victim['public_token']}").json()
    assert me_victim["wallet_balance_paise"] == 10000
    me_saved = client.get(f"/api/v1/me/{c_saved['public_token']}").json()
    assert me_saved["wallet_balance_paise"] == 5000


def test_mixup_validation_and_generic_items(mixup_env) -> None:
    client, _ = mixup_env
    apple = _item_by_name(client, "Apple")
    banana = _item_by_name(client, "Banana")

    # Same product rejected.
    same = client.post(
        "/api/v1/control/price-mixup",
        headers=HEADERS,
        json={"affected_item_id": apple["id"], "source_item_id": apple["id"]},
    )
    assert same.status_code == 422

    # Source cheaper than affected rejected.
    lower = client.post(
        "/api/v1/control/price-mixup",
        headers=HEADERS,
        json={"affected_item_id": banana["id"], "source_item_id": apple["id"]},
    )
    assert lower.status_code == 422

    # Works for ANY two catalog items (e.g., Electronics items).
    usb = _item_by_name(client, "USB-C Cable")
    charger = _item_by_name(client, "Fast Charger 25W")
    assert charger["unit_price_paise"] > usb["unit_price_paise"]

    with patch("app.ai.provider._call_gemini_rest", side_effect=RuntimeError("down")):
        res = client.post(
            "/api/v1/control/price-mixup",
            headers=HEADERS,
            json={"affected_item_id": usb["id"], "source_item_id": charger["id"]},
        )
    assert res.status_code == 201
    det = res.json()["detected_incident"]
    assert det is not None
    assert "USB-C Cable is charged at Fast Charger 25W's price" in det["alert_message"]
