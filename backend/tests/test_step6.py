import ast
from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.ai.auditor_llm import (
    AUDITOR_PROMPT_VERSION,
    _format_evidence_for_auditor,
    combine_audit_verdicts,
    compute_auditor_request_hash,
    humanize_audit_note,
)
from app.ai.provider import AIUnavailableError, TransientGeminiError, generate_json_with_cache
from app.config import BACKEND_DIR, get_settings
from app.db import Base, build_engine, get_db
from app.main import app
from app.models.catalog import AgentAction
from app.models.incident import RefundPayout, RefundPlan, RefundPlanLine
from app.models.order import Customer, Order
from app.services.seed import seed_grocery_if_empty

PIN = "9517"
HEADERS = {"X-Manager-Pin": PIN}


@pytest.fixture()
def step6_env(tmp_path, monkeypatch) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    monkeypatch.setenv("MANAGER_PIN", PIN)
    monkeypatch.setenv("CART_SIGNING_SECRET", "step6-cart-secret-value")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-step6")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_BACKUP_MODEL", "gemini-3.6-flash")
    get_settings.cache_clear()

    db_file = tmp_path / "test_step6.db"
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
        yield client, TestSession

    app.dependency_overrides.clear()
    eng.dispose()
    get_settings.cache_clear()


def test_auditor_math_does_not_import_planner_or_pricing() -> None:
    path = Path(BACKEND_DIR) / "app" / "engine" / "auditor_math.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert "planner" not in node.module
            assert "pricing" not in node.module
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "planner" not in alias.name
                assert "pricing" not in alias.name


def test_gemini_retry_once_then_backup_model_36_flash(step6_env) -> None:
    _client, TestSession = step6_env
    calls: list[str] = []

    def fake_503_then_backup(*, model, **_kwargs):
        calls.append(model)
        if len(calls) <= 2:
            raise TransientGeminiError(f"Gemini API returned HTTP 503 on {model}.")
        return {"ok": True}

    with TestSession() as db:
        with patch("app.ai.provider._call_gemini_rest", side_effect=fake_503_then_backup):
            res = generate_json_with_cache(
                db,
                role="investigator",
                request_hash="retry-test-hash-1",
                system_instruction="sys",
                user_prompt="user",
            )
    assert calls == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.6-flash"]
    assert res.model_name == "gemini-3.6-flash"
    assert res.cached is False

    # All 3 failing with no cache -> AIUnavailableError (-> REVIEW).
    fail_calls: list[str] = []

    def always_timeout(*, model, **_kwargs):
        fail_calls.append(model)
        raise TransientGeminiError("timeout")

    with TestSession() as db:
        with patch("app.ai.provider._call_gemini_rest", side_effect=always_timeout):
            with pytest.raises(AIUnavailableError):
                generate_json_with_cache(
                    db,
                    role="investigator",
                    request_hash="never-cached-hash",
                    system_instruction="sys",
                    user_prompt="user",
                )
    assert fail_calls == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.6-flash"]


def test_llm_cannot_override_code_reject_or_review() -> None:
    assert combine_audit_verdicts("REJECT", "PASS") == "REJECT"
    assert combine_audit_verdicts("REJECT", "REVIEW") == "REJECT"
    assert combine_audit_verdicts("REVIEW", "PASS") == "REVIEW"
    assert combine_audit_verdicts("PASS", "REJECT") == "REVIEW"
    assert combine_audit_verdicts("PASS", "REVIEW") == "REVIEW"
    assert combine_audit_verdicts("PASS", "SKIPPED") == "REVIEW"
    assert combine_audit_verdicts("PASS", "PASS") == "PASS"


def test_auditor_v2_cache_bust_and_clear_mismatch_labels() -> None:
    import hashlib, json

    assert AUDITOR_PROMPT_VERSION == "auditor-v3"
    human = humanize_audit_note(
        "action_matches_approved_ticket is false and code_verdict is PASS"
    )
    assert "action_matches_approved_ticket" not in human
    assert "code_verdict" not in human
    assert "approved ticket" in human
    assert "independent math checks passed" in human
    ev = _format_evidence_for_auditor(
        {
            "ticket": {"exists": True, "ticket_code": "T1", "target_item_name": "Premium Tea", "approved_price_paise": 14000},
            "agent_action": {"action_code": "A1", "target_item_name": "Tomato", "before_price_paise": 10000, "after_price_paise": 14000, "claimed_approved": True},
            "checks": {"product_mismatch": True, "price_mismatch": False, "proof_valid": False, "untrusted_approval_claim": True},
        }
    )
    # Must NOT expose ambiguous "proof_valid: False" to the LLM auditor.
    assert "proof_valid" not in json.dumps(ev)
    assert ev["comparison"]["product_differs_from_ticket"] is True
    assert ev["comparison"]["action_matches_approved_ticket"] is False

    # v2 hash must differ from old unversioned v1 cache hash.
    payload = {"complaint": "tomato", "evidence": ev, "plan_summary": {"total_refund_paise": 24000}}
    old_v1_hash = hashlib.sha256(
        json.dumps({"role": "auditor", **payload}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    new_v2_hash = compute_auditor_request_hash(payload)
    assert new_v2_hash != old_v1_hash


def test_full_audit_approve_execute_double_click_and_me_notice(step6_env) -> None:
    client, TestSession = step6_env
    with TestSession() as db:
        action = db.execute(
            select(AgentAction).where(AgentAction.action_code == "ACT-001")
        ).scalar_one()

    # Step 1-2 (manual) -> Step 3 -> Step 4
    inc = client.post(
        "/api/v1/incidents",
        headers=HEADERS,
        json={"complaint_text": "Tomatoes overcharged", "agent_action_id": action.id},
    ).json()
    inc_id = inc["id"]
    client.post(f"/api/v1/incidents/{inc_id}/trace", headers=HEADERS)
    planned = client.post(f"/api/v1/incidents/{inc_id}/plan", headers=HEADERS).json()
    plan = planned["current_plan"]

    # Real formula values from demo.json: Paid 980 - Correct 700 - Already refunded 40 = Owed 240.
    assert plan["total_paid_paise"] == 98000
    assert plan["total_correct_paise"] == 70000
    assert plan["total_previous_refunded_paise"] == 4000
    assert plan["total_refund_paise"] == 24000

    # Execute before approval MUST fail with 409.
    assert client.post(f"/api/v1/incidents/{inc_id}/execute", headers=HEADERS).status_code == 409

    # Step 5: Audit (mock LLM challenger returning PASS).
    with patch(
        "app.ai.provider._call_gemini_rest",
        return_value={"verdict": "PASS", "challenges": ["Ticket clearly mismatches Tomato."]},
    ):
        audited = client.post(f"/api/v1/incidents/{inc_id}/audit", headers=HEADERS)
    assert audited.status_code == 200
    aud_plan = audited.json()["current_plan"]
    assert aud_plan["audit_code_verdict"] == "PASS"
    assert aud_plan["audit_llm_verdict"] == "PASS"
    assert aud_plan["audit_verdict"] == "PASS"
    assert aud_plan["audit_recomputed_total_paise"] == 24000

    # Wrong PIN or wrong plan_hash rejected on approve.
    assert (
        client.post(
            f"/api/v1/incidents/{inc_id}/approve",
            headers={"X-Manager-Pin": "0000"},
            json={"plan_id": aud_plan["id"], "plan_hash": aud_plan["plan_hash"]},
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"/api/v1/incidents/{inc_id}/approve",
            headers=HEADERS,
            json={"plan_id": aud_plan["id"], "plan_hash": "0" * 64},
        ).status_code
        == 409
    )

    # Step 6: Approve with real PIN and matching plan_hash.
    approved = client.post(
        f"/api/v1/incidents/{inc_id}/approve",
        headers=HEADERS,
        json={
            "plan_id": aud_plan["id"],
            "plan_hash": aud_plan["plan_hash"],
            "approver_label": "Judge Lead",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["current_plan"]["approval_status"] == "active"

    # Steps 7-8: Execute!
    exec1 = client.post(f"/api/v1/incidents/{inc_id}/execute", headers=HEADERS)
    assert exec1.status_code == 200
    e1 = exec1.json()
    assert e1["execution"]["already_executed"] is False
    assert e1["execution"]["paid_count"] == 4
    assert e1["execution"]["total_paid_now_paise"] == 24000
    assert e1["still_owed_paise"] == 0
    assert e1["current_step"] == 8
    assert e1["status"] == "completed"

    # Double click -> pays once only!
    exec2 = client.post(f"/api/v1/incidents/{inc_id}/execute", headers=HEADERS)
    assert exec2.status_code == 200
    assert exec2.json()["execution"]["already_executed"] is True
    assert exec2.json()["execution"]["paid_count"] == 0
    assert exec2.json()["still_owed_paise"] == 0

    # Verify DB invariants: every reconpay_executor payout has non-null agent_action_id.
    with TestSession() as db:
        payouts = db.execute(
            select(RefundPayout).where(RefundPayout.source == "reconpay_executor")
        ).scalars().all()
        assert len(payouts) == 4
        assert all(p.agent_action_id == action.id for p in payouts)
        assert sum(p.amount_paise for p in payouts) == 24000

        # Public /me/{token} for ORD-0004 (had Rs 40 prior + Rs 80 ReconPay = Rs 120 wallet!).
        ord4 = db.execute(select(Order).where(Order.order_number == "ORD-0004")).scalar_one()
        cust4 = db.get(Customer, ord4.customer_id)
        token4 = cust4.public_token

    me_res = client.get(f"/api/v1/me/{token4}")
    assert me_res.status_code == 200
    me_body = me_res.json()
    assert me_body["wallet_balance_paise"] == 12000
    assert me_body["total_returned_paise"] == 12000
    assert len(me_body["orders"][0]["refunds"]) == 2
    assert any(len(r["breakdown"]) >= 1 for r in me_body["orders"][0]["refunds"])

    # Invalid token -> 404; display-name lookup route does not exist.
    assert client.get("/api/v1/me/not-a-real-token").status_code == 404
    assert client.get("/api/v1/me/lookup?display_name=Divya").status_code == 404


def test_tampered_plan_rejected_by_audit_and_execute(step6_env) -> None:
    client, TestSession = step6_env
    with TestSession() as db:
        action = db.execute(
            select(AgentAction).where(AgentAction.action_code == "ACT-001")
        ).scalar_one()

    inc = client.post(
        "/api/v1/incidents",
        headers=HEADERS,
        json={"complaint_text": "Tomatoes overcharged", "agent_action_id": action.id},
    ).json()
    inc_id = inc["id"]
    planned = client.post(f"/api/v1/incidents/{inc_id}/plan", headers=HEADERS).json()
    plan_id = planned["current_plan"]["id"]

    # Tamper directly in DB: inflate one line's refund by 5000 paise!
    with TestSession() as db:
        line = db.execute(
            select(RefundPlanLine).where(
                RefundPlanLine.plan_id == plan_id,
                RefundPlanLine.disposition == "affected",
            )
        ).scalars().first()
        line.calculated_refund_paise += 5000
        plan = db.get(RefundPlan, plan_id)
        plan.total_refund_paise += 5000
        db.commit()

    # Even if LLM says PASS, code MUST output REJECT and final MUST stay REJECT!
    with patch(
        "app.ai.provider._call_gemini_rest",
        return_value={"verdict": "PASS", "challenges": []},
    ):
        audited = client.post(f"/api/v1/incidents/{inc_id}/audit", headers=HEADERS)
    assert audited.status_code == 200
    aud_plan = audited.json()["current_plan"]
    assert aud_plan["audit_code_verdict"] == "REJECT"
    assert aud_plan["audit_llm_verdict"] == "PASS"
    assert aud_plan["audit_verdict"] == "REJECT"

    # Approval MUST be blocked!
    blocked = client.post(
        f"/api/v1/incidents/{inc_id}/approve",
        headers=HEADERS,
        json={"plan_id": plan_id, "plan_hash": aud_plan["plan_hash"]},
    )
    assert blocked.status_code == 409
