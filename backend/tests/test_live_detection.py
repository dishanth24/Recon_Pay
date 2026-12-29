"""Tests for the 4-step Live Detection (/live) parent-variant mismatch flow."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.config import get_settings
from app.db import Base, build_engine, get_db
from app.main import app
from app.models.incident import RefundPayout
from app.models.order import Order
from app.services.seed import seed_grocery_if_empty

TEST_PIN = "live-pin-2026"
HEADERS = {"X-Manager-Pin": TEST_PIN}


@pytest.fixture()
def live_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MANAGER_PIN", TEST_PIN)
    monkeypatch.setenv("CART_SIGNING_SECRET", "live-signing-secret-at-least-32-chars")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    get_settings.cache_clear()

    db_file = tmp_path / "live.db"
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


def test_live_detection_requires_pin(live_env) -> None:
    client, _ = live_env
    assert client.get("/api/v1/live/state").status_code == 401
    assert client.post("/api/v1/live/step1-approve", json={"price_rs": "150"}).status_code == 401


def test_live_detection_full_4_steps_double_refund_blocked_and_reset_twice(live_env) -> None:
    client, TestSession = live_env

    # Initial state ensures Apple, Shimla Apple (variant), and Beans (₹220/kg) exist.
    st0 = client.get("/api/v1/live/state", headers=HEADERS).json()
    assert st0["products"]["parent"]["name"] == "Apple"
    assert st0["products"]["variant"]["name"] == "Shimla Apple"
    assert st0["products"]["source"]["name"] == "Beans"
    assert st0["products"]["source"]["current_price_paise"] == 22000
    assert st0["step2"]["unlocked"] is False
    assert st0["step3"]["unlocked"] is False
    assert st0["step4"]["unlocked"] is False

    # Step 2 blocked before Step 1.
    assert client.post("/api/v1/live/step2-glitch", headers=HEADERS).status_code == 409

    # Step 1: Approve Apple ₹150.
    st1 = client.post(
        "/api/v1/live/step1-approve",
        headers=HEADERS,
        json={"price_rs": "150", "approver_label": "Dishanth"},
    )
    assert st1.status_code == 200
    body1 = st1.json()
    assert body1["step1"]["done"] is True
    assert body1["step1"]["approved_price_paise"] == 15000
    assert body1["products"]["parent"]["current_price_paise"] == 15000
    assert body1["products"]["variant"]["current_price_paise"] == 15000
    assert body1["step2"]["unlocked"] is True

    # Step 2: List Shimla Apple with backend glitch (AI fails -> detection MUST still work!).
    with patch("app.ai.provider._call_gemini_rest", side_effect=TimeoutError("offline")):
        st2 = client.post("/api/v1/live/step2-glitch", headers=HEADERS)
    assert st2.status_code == 201
    body2 = st2.json()
    assert body2["step2"]["glitch_active"] is True
    assert body2["step2"]["shop_price_paise"] == 22000
    assert body2["step2"]["alert"] is not None
    assert (
        body2["step2"]["alert"]["message"]
        == "Detected by ReconPay: Shimla Apple is charged at Beans' price. Expected ₹150, charged ₹220."
    )
    # Normal shop catalog reflects ₹220 on Shimla Apple.
    shop_cat = client.get("/api/v1/shop/catalog").json()["items"]
    shimla_shop = next(i for i in shop_cat if i["name"] == "Shimla Apple")
    assert shimla_shop["unit_price_paise"] == 22000

    # Only one active glitch at a time!
    assert client.post("/api/v1/live/step2-glitch", headers=HEADERS).status_code == 409

    # Step 3: Customer buys 2 kg via real checkout -> paid ₹440.
    st3 = client.post(
        "/api/v1/live/step3-buy",
        headers=HEADERS,
        json={"customer_name": "Meera", "quantity": "2"},
    )
    assert st3.status_code == 201
    assert st3.json()["last_order"]["paid_paise"] == 44000
    assert st3.json()["step3"]["order_count"] == 1

    # Also verify Fix Price restores ₹150 and auto-runs trace, calculate, and dual audit.
    llm_pass = {
        "verdict": "PASS",
        "challenges": ["Verified Shimla Apple charged at Beans' ₹220 instead of Apple's approved ₹150."],
    }
    with patch("app.ai.provider._call_gemini_rest", return_value=llm_pass):
        fix_res = client.post("/api/v1/live/step3-fix-price", headers=HEADERS)
    assert fix_res.status_code == 200
    body4 = fix_res.json()
    assert body4["products"]["variant"]["current_price_paise"] == 15000
    assert body4["step4"]["unlocked"] is True
    assert body4["step4"]["has_affected_orders"] is True
    assert body4["step4"]["total_paid_paise"] == 44000
    assert body4["step4"]["total_correct_paise"] == 30000
    assert body4["step4"]["total_already_refunded_paise"] == 0
    assert body4["step4"]["total_refund_paise"] == 14000  # ₹440 - ₹300 = ₹140!
    row = body4["step4"]["rows"][0]
    assert row["customer_name"] == "Meera"
    assert row["quantity_milli"] == 2000
    assert row["refund_paise"] == 14000

    plan = body4["incident"]["current_plan"]
    assert plan["audit_code_verdict"] == "PASS"
    assert plan["audit_llm_verdict"] == "PASS"
    assert plan["audit_verdict"] == "PASS"

    # Refund blocked before manager approval.
    assert client.post("/api/v1/live/step4-refund", headers=HEADERS).status_code == 409

    # Manager approves and executes refund -> ₹140 receipt.
    app_res = client.post(
        "/api/v1/live/step4-approve",
        headers=HEADERS,
        json={"plan_id": plan["id"], "plan_hash": plan["plan_hash"], "approver_label": "Manager"},
    )
    assert app_res.status_code == 200

    ref1 = client.post("/api/v1/live/step4-refund", headers=HEADERS)
    assert ref1.status_code == 200
    assert ref1.json()["execution"]["total_paid_now_paise"] == 14000
    assert len(ref1.json()["step4"]["receipts"]) == 1
    assert ref1.json()["step4"]["receipts"][0]["amount_paise"] == 14000

    # Second refund must be idempotent / blocked from paying again!
    ref2 = client.post("/api/v1/live/step4-refund", headers=HEADERS)
    assert ref2.status_code == 200
    assert ref2.json()["execution"]["already_executed"] is True
    assert ref2.json()["execution"]["total_paid_now_paise"] == 0
    inc_id = body4["incident"]["id"]
    with TestSession() as db:
        payouts = db.execute(
            select(RefundPayout).where(RefundPayout.incident_id == inc_id)
        ).scalars().all()
        assert len(payouts) == 1
        assert payouts[0].amount_paise == 14000

    # Start again must work TWICE in a row and preserve original 7 seeded orders!
    rst1 = client.post("/api/v1/live/reset", headers=HEADERS)
    assert rst1.status_code == 200
    assert rst1.json()["step1"]["done"] is False
    assert rst1.json()["step2"]["unlocked"] is False
    assert rst1.json()["step3"]["orders"] == []
    assert rst1.json()["incident"] is None

    rst2 = client.post("/api/v1/live/reset", headers=HEADERS)
    assert rst2.status_code == 200
    assert rst2.json()["step1"]["done"] is False

    with TestSession() as db:
        remaining_orders = db.execute(select(Order)).scalars().all()
        assert len(remaining_orders) == 7  # Original demo ORD-0001..ORD-0007 untouched!


def test_live_detection_zero_orders_never_completes_zero_refund(live_env) -> None:
    client, _ = live_env
    client.post("/api/v1/live/step1-approve", headers=HEADERS, json={"price_rs": "150"})
    with patch("app.ai.provider._call_gemini_rest", side_effect=TimeoutError("offline")):
        client.post("/api/v1/live/step2-glitch", headers=HEADERS)

    with patch("app.ai.provider._call_gemini_rest", return_value={"verdict": "PASS", "challenges": ["ok"]}):
        fix = client.post("/api/v1/live/step3-fix-price", headers=HEADERS)
    assert fix.status_code == 200
    body = fix.json()
    assert body["step4"]["unlocked"] is True
    assert body["step4"]["has_affected_orders"] is False
    assert body["step4"]["total_refund_paise"] == 0
    assert body["incident"]["status"] == "no_owed"

    # Attempting to approve or execute a ₹0 refund MUST be rejected!
    assert client.post("/api/v1/live/step4-refund", headers=HEADERS).status_code == 409
