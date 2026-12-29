from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.config import get_settings
from app.db import Base, build_engine, get_db
from app.main import app
from app.services.seed import seed_grocery_if_empty

PIN = "4815"
HEADERS = {"X-Manager-Pin": PIN}


@pytest.fixture()
def inc_client(tmp_path, monkeypatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("MANAGER_PIN", PIN)
    monkeypatch.setenv("CART_SIGNING_SECRET", "step4-test-secret-value")
    get_settings.cache_clear()

    db_file = tmp_path / "test_step4.db"
    eng = build_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autocommit=False, autoflush=False, class_=Session)
    with TestSession() as db:
        seed_grocery_if_empty(db)

    def _override():
        with TestSession() as session:
            yield session

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    eng.dispose()
    get_settings.cache_clear()


def test_incident_routes_require_manager_pin(inc_client: TestClient) -> None:
    assert inc_client.get("/api/v1/incidents").status_code == 401
    assert inc_client.get("/api/v1/incidents", headers={"X-Manager-Pin": "9999"}).status_code == 401
    assert (
        inc_client.post(
            "/api/v1/incidents",
            json={"complaint_text": "Overcharged", "agent_action_id": 1},
        ).status_code
        == 401
    )


def test_manual_war_room_flow_matches_demo_json_and_does_not_fake_steps(
    inc_client: TestClient,
) -> None:
    listing = inc_client.get("/api/v1/incidents", headers=HEADERS)
    assert listing.status_code == 200
    actions = listing.json()["agent_actions"]
    act1 = next(a for a in actions if a["action_code"] == "ACT-001")

    # Empty complaint rejected.
    bad = inc_client.post(
        "/api/v1/incidents",
        headers=HEADERS,
        json={"complaint_text": "   ", "agent_action_id": act1["id"]},
    )
    assert bad.status_code == 422

    # Create incident with manual selection.
    created = inc_client.post(
        "/api/v1/incidents",
        headers=HEADERS,
        json={
            "complaint_text": "Customers say tomatoes were billed too high.",
            "agent_action_id": act1["id"],
        },
    )
    assert created.status_code == 201
    inc = created.json()
    inc_id = inc["id"]
    assert inc["selection_mode"] == "manual_selection"
    assert inc["current_step"] == 2
    assert inc["evidence"]["checks"]["product_mismatch"] is True
    assert inc["evidence"]["checks"]["untrusted_approval_claim"] is True

    # Steps 5-8 are now built and start locked until earlier steps finish.
    for step in inc["pipeline"][4:]:
        assert step["status"] == "locked"

    # One incident per agent action enforced.
    dup = inc_client.post(
        "/api/v1/incidents",
        headers=HEADERS,
        json={"complaint_text": "Second complaint", "agent_action_id": act1["id"]},
    )
    assert dup.status_code == 409

    # Step 3: Trace.
    traced = inc_client.post(f"/api/v1/incidents/{inc_id}/trace", headers=HEADERS)
    assert traced.status_code == 200
    assert traced.json()["current_step"] == 3
    assert traced.json()["current_plan"]["status"] == "traced"

    # Step 4: Calculate plan -> exact demo.json numbers (4 affected, 3 excluded, Rs 240).
    planned = inc_client.post(f"/api/v1/incidents/{inc_id}/plan", headers=HEADERS)
    assert planned.status_code == 200
    data = planned.json()
    assert data["current_step"] == 4
    assert data["still_owed_paise"] == 24000
    plan = data["current_plan"]
    assert plan["status"] == "planned"
    assert plan["affected_count"] == 4
    assert plan["excluded_count"] == 3
    assert plan["review_count"] == 0
    assert plan["total_refund_paise"] == 24000
    assert len(plan["plan_hash"]) == 64

    # Check breakdown present on every row & old cart flag on ORD-0006.
    by_ord = {l["order_number"]: l for l in plan["lines"]}
    assert by_ord["ORD-0006"]["from_saved_cart"] is True
    assert by_ord["ORD-0006"]["calculated_refund_paise"] == 4000
    assert by_ord["ORD-0004"]["previous_refunded_paise"] == 4000
    assert by_ord["ORD-0004"]["calculated_refund_paise"] == 8000
    assert all(len(l["breakdown"]) >= 1 for l in plan["lines"])

    # Recalculating creates a new immutable plan_version.
    replanned = inc_client.post(f"/api/v1/incidents/{inc_id}/plan", headers=HEADERS)
    assert replanned.status_code == 200
    assert replanned.json()["current_plan"]["plan_version"] == 3
