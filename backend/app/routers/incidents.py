import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.auditor_llm import combine_audit_verdicts, run_llm_audit_challenge
from app.ai.investigator import investigate_complaint
from app.auth import require_manager_pin
from app.db import get_db
from app.engine.auditor_math import audit_plan_math
from app.engine.planner import build_refund_plan
from app.engine.tracer import trace_orders
from app.models.catalog import AgentAction, Item, PricingRule, WorkTicket, iso_utc, utcnow
from app.models.incident import Incident, RefundPlan, RefundPlanLine
from app.models.order import Customer, Order, OrderItem
from app.models.system import AuditLog
from app.schemas.api import (
    IncidentApproveRequest,
    IncidentCreateRequest,
    IncidentInvestigateRequest,
    IncidentSelectActionRequest,
)
from app.services.audit_log import record_audit_log
from app.services.executor import (
    ExecutionBlockedError,
    approve_refund_plan,
    execute_approved_refunds,
)
from app.services.planning_service import (
    build_error_window_from_db,
    load_pack_order_snapshots,
)
from app.services.rules import get_active_pack

router = APIRouter(
    prefix="/api/v1/incidents",
    tags=["incidents"],
    dependencies=[Depends(require_manager_pin)],
)


def _build_evidence(
    db: Session,
    action: AgentAction,
    *,
    mode: str = "manual_selection",
    verification_checks: dict[str, bool] | None = None,
) -> dict[str, Any]:
    ticket = db.get(WorkTicket, action.ticket_id) if action.ticket_id else None
    before_rule = db.get(PricingRule, action.before_rule_id) if action.before_rule_id else None
    after_rule = db.get(PricingRule, action.after_rule_id) if action.after_rule_id else None

    ticket_item = (
        db.get(Item, ticket.target_item_id) if ticket and ticket.target_item_id else None
    )
    action_item_id = (
        after_rule.item_id
        if after_rule and after_rule.item_id is not None
        else (before_rule.item_id if before_rule else None)
    )
    action_item = db.get(Item, action_item_id) if action_item_id is not None else None

    ticket_price = (
        (ticket.approved_params_json or {}).get("unit_price_paise") if ticket else None
    )
    before_price = (
        (before_rule.params_json or {}).get("unit_price_paise") if before_rule else None
    )
    after_price = (
        (after_rule.params_json or {}).get("unit_price_paise") if after_rule else None
    )

    product_mismatch = (
        ticket is None
        or ticket.target_item_id is None
        or action_item_id is None
        or ticket.target_item_id != action_item_id
    )
    price_mismatch = (
        ticket is None or ticket_price is None or after_price != ticket_price
    )

    window_end = after_rule.effective_to if after_rule else None
    if window_end is None and action.reverted_by_action_id is not None:
        rb = db.get(AgentAction, action.reverted_by_action_id)
        if rb is not None:
            window_end = rb.acted_at

    return {
        "mode": mode,
        "verification": verification_checks
        or {"ids_verified": True, "prices_verified": True},
        "ticket": {
            "exists": ticket is not None,
            "id": ticket.id if ticket else None,
            "ticket_code": ticket.ticket_code if ticket else None,
            "title": ticket.title if ticket else "No ticket linked",
            "body": ticket.body if ticket else "Agent acted without referencing a work ticket.",
            "target_item_id": ticket.target_item_id if ticket else None,
            "target_item_name": ticket_item.name if ticket_item else None,
            "target_unit": ticket_item.unit if ticket_item else None,
            "approved_price_paise": ticket_price,
            "status": ticket.status if ticket else "missing",
            "created_at": iso_utc(ticket.created_at) if ticket else None,
        },
        "agent_action": {
            "id": action.id,
            "action_code": action.action_code,
            "agent_name": action.agent_name,
            "summary": action.summary,
            "claimed_approved": action.claimed_approved,
            "target_item_id": action_item_id,
            "target_item_name": action_item.name if action_item else "Unknown",
            "target_unit": action_item.unit if action_item else None,
            "before_price_paise": before_price,
            "after_price_paise": after_price,
            "before_rule_id": action.before_rule_id,
            "after_rule_id": action.after_rule_id,
            "window_start": iso_utc(after_rule.effective_from if after_rule else action.acted_at),
            "window_end": iso_utc(window_end),
            "is_rolled_back": window_end is not None,
            "acted_at": iso_utc(action.acted_at),
        },
        "checks": {
            "product_mismatch": product_mismatch,
            "price_mismatch": price_mismatch,
            "proof_valid": not product_mismatch and not price_mismatch,
            "untrusted_approval_claim": bool(
                action.claimed_approved and (product_mismatch or price_mismatch)
            ),
        },
    }


def _build_pipeline_steps(
    incident: Incident, current_plan: RefundPlan | None
) -> list[dict[str, Any]]:
    has_trace = current_plan is not None
    has_plan = current_plan is not None and current_plan.status == "planned"
    inv_mode = (incident.investigation_json or {}).get("mode", "manual_selection")
    has_action = incident.agent_action_id is not None

    if not has_action:
        step2_status, step2_note = "review", "REVIEW"
    elif inv_mode == "auto_mixup":
        step2_status = "done"
        step2_note = "Detected by ReconPay"
    elif inv_mode == "ai_investigator":
        step2_status = "done"
        step2_note = "AI · cached" if incident.ai_cached else "AI verified"
    else:
        step2_status = "manual"
        step2_note = "manual selection"

    return [
        {
            "step": 1,
            "key": "complaint",
            "label": "Detection" if inv_mode == "auto_mixup" else "Complaint",
            "status": "done",
            "note": "Auto-detected" if inv_mode == "auto_mixup" else "Received",
        },
        {
            "step": 2,
            "key": "investigate",
            "label": "Investigate",
            "status": step2_status,
            "note": step2_note,
        },
        {
            "step": 3,
            "key": "trace",
            "label": "Trace",
            "status": "done" if has_trace else ("ready" if has_action else "locked"),
            "note": (
                f"{current_plan.affected_count + current_plan.excluded_count + current_plan.review_count} checked"
                if has_plan
                else ("traced" if has_trace else ("Ready to run" if has_action else "Pick action"))
            ),
        },
        {
            "step": 4,
            "key": "calculate",
            "label": "Calculate",
            "status": (
                "review"
                if has_plan and current_plan.review_count > 0
                else ("done" if has_plan else ("ready" if has_trace else "locked"))
            ),
            "note": (
                "Needs review"
                if has_plan and current_plan.review_count > 0
                else (
                    "₹0 owed"
                    if has_plan and current_plan.total_refund_paise == 0
                    else (f"Plan v{current_plan.plan_version}" if has_plan else "After trace")
                )
            ),
        },
        {
            "step": 5,
            "key": "audit",
            "label": "Audit",
            "status": (
                "done"
                if current_plan and current_plan.audit_verdict == "PASS"
                else (
                    "review"
                    if current_plan and current_plan.audit_verdict in {"REVIEW", "REJECT"}
                    else ("ready" if has_plan else "locked")
                )
            ),
            "note": (
                current_plan.audit_verdict
                if current_plan and current_plan.audit_verdict
                else ("Ready" if has_plan else "After calc")
            ),
        },
        {
            "step": 6,
            "key": "approve",
            "label": "Approve",
            "status": (
                "done"
                if current_plan and current_plan.approval_status in {"active", "executed"}
                else (
                    "ready"
                    if current_plan and current_plan.audit_verdict == "PASS"
                    else "locked"
                )
            ),
            "note": (
                "Approved"
                if current_plan and current_plan.approval_status in {"active", "executed"}
                else (
                    "Hold to sign"
                    if current_plan and current_plan.audit_verdict == "PASS"
                    else "Needs PASS"
                )
            ),
        },
        {
            "step": 7,
            "key": "refund",
            "label": "Refund",
            "status": (
                "done"
                if current_plan and current_plan.approval_status == "executed"
                else (
                    "ready"
                    if current_plan and current_plan.approval_status == "active"
                    else "locked"
                )
            ),
            "note": (
                "Executed"
                if current_plan and current_plan.approval_status == "executed"
                else (
                    "Ready"
                    if current_plan and current_plan.approval_status == "active"
                    else "Needs sign-off"
                )
            ),
        },
        {
            "step": 8,
            "key": "confirm",
            "label": "Confirm",
            "status": "done" if incident.status == "completed" else "locked",
            "note": "All returned" if incident.status == "completed" else "Pending",
        },
    ]


def _serialize_snapshot(db: Session, incident: Incident) -> dict[str, Any]:
    current_plan = db.execute(
        select(RefundPlan)
        .where(RefundPlan.incident_id == incident.id, RefundPlan.is_current.is_(True))
        .order_by(RefundPlan.plan_version.desc())
    ).scalars().first()

    plan_payload: dict[str, Any] | None = None
    if current_plan is not None:
        raw_lines = db.execute(
            select(RefundPlanLine)
            .where(RefundPlanLine.plan_id == current_plan.id)
            .order_by(RefundPlanLine.order_id, RefundPlanLine.id)
        ).scalars().all()

        order_ids = list({l.order_id for l in raw_lines})
        orders_by_id = (
            {
                o.id: o
                for o in db.execute(select(Order).where(Order.id.in_(order_ids))).scalars().all()
            }
            if order_ids
            else {}
        )
        cust_ids = list({l.customer_id for l in raw_lines})
        custs_by_id = (
            {
                c.id: c
                for c in db.execute(
                    select(Customer).where(Customer.id.in_(cust_ids))
                ).scalars().all()
            }
            if cust_ids
            else {}
        )
        oi_ids = [l.order_item_id for l in raw_lines if l.order_item_id is not None]
        ois_by_id = (
            {
                oi.id: oi
                for oi in db.execute(
                    select(OrderItem).where(OrderItem.id.in_(oi_ids))
                ).scalars().all()
            }
            if oi_ids
            else {}
        )
        all_ois = (
            db.execute(select(OrderItem).where(OrderItem.order_id.in_(order_ids))).scalars().all()
            if order_ids
            else []
        )
        items_by_order: dict[int, list[OrderItem]] = {}
        for oi in all_ois:
            items_by_order.setdefault(oi.order_id, []).append(oi)

        lines_out = []
        for l in raw_lines:
            ord_obj = orders_by_id.get(l.order_id)
            cust = custs_by_id.get(l.customer_id)
            target_oi = ois_by_id.get(l.order_item_id) if l.order_item_id else None
            order_items_list = items_by_order.get(l.order_id, [])
            is_old_cart = bool(
                ord_obj
                and incident.window_end is not None
                and ord_obj.pricing_snapshot_at < incident.window_end
                and ord_obj.placed_at >= incident.window_end
            )
            lines_out.append(
                {
                    "id": l.id,
                    "order_id": l.order_id,
                    "order_number": ord_obj.order_number if ord_obj else f"ORD-{l.order_id}",
                    "order_item_id": l.order_item_id,
                    "dedup_key": l.dedup_key,
                    "customer_display_name": cust.display_name if cust else "Unknown",
                    "customer_me_path": f"/me/{cust.public_token}" if cust else None,
                    "order_status": ord_obj.status if ord_obj else "unknown",
                    "from_saved_cart": bool(
                        ord_obj and (ord_obj.saved_cart_jti is not None or is_old_cart)
                    ),
                    "pricing_snapshot_at": iso_utc(ord_obj.pricing_snapshot_at) if ord_obj else None,
                    "placed_at": iso_utc(ord_obj.placed_at) if ord_obj else None,
                    "target_item_name": target_oi.item_name_snapshot if target_oi else None,
                    "target_unit": target_oi.unit_snapshot if target_oi else None,
                    "target_quantity_milli": target_oi.quantity_milli if target_oi else None,
                    "target_unit_price_paise": target_oi.unit_price_paise if target_oi else None,
                    "applied_price_rule_id": target_oi.applied_price_rule_id if target_oi else None,
                    "items_summary": [
                        {
                            "name": oi.item_name_snapshot,
                            "unit": oi.unit_snapshot,
                            "quantity_milli": oi.quantity_milli,
                            "unit_price_paise": oi.unit_price_paise,
                            "line_subtotal_paise": oi.line_subtotal_paise,
                        }
                        for oi in order_items_list
                    ],
                    "disposition": l.disposition,
                    "reason_code": l.reason_code,
                    "reason_text": l.reason_text,
                    "paid_paise": l.paid_paise,
                    "correct_total_paise": l.correct_total_paise,
                    "previous_refunded_paise": l.previous_refunded_paise,
                    "refundable_balance_paise": l.refundable_balance_paise,
                    "calculated_refund_paise": l.calculated_refund_paise,
                    "breakdown": l.breakdown_json or [],
                }
            )

        plan_payload = {
            "id": current_plan.id,
            "plan_version": current_plan.plan_version,
            "status": current_plan.status,
            "plan_hash": current_plan.plan_hash,
            "total_paid_paise": current_plan.total_paid_paise,
            "total_correct_paise": current_plan.total_correct_paise,
            "total_previous_refunded_paise": current_plan.total_previous_refunded_paise,
            "total_refund_paise": current_plan.total_refund_paise,
            "affected_count": current_plan.affected_count,
            "excluded_count": current_plan.excluded_count,
            "review_count": current_plan.review_count,
            "audit_verdict": current_plan.audit_verdict,
            "audit_code_verdict": current_plan.audit_code_verdict,
            "audit_recomputed_total_paise": current_plan.audit_recomputed_total_paise,
            "audit_discrepancies": current_plan.audit_discrepancies_json or [],
            "audit_llm_verdict": current_plan.audit_llm_verdict,
            "audit_llm_challenges": current_plan.audit_llm_challenges_json or [],
            "audit_llm_cached": current_plan.audit_llm_cached,
            "audited_at": iso_utc(current_plan.audited_at),
            "approved_plan_hash": current_plan.approved_plan_hash,
            "approved_amount_paise": current_plan.approved_amount_paise,
            "approver_label": current_plan.approver_label,
            "pin_verified": current_plan.pin_verified,
            "approval_status": current_plan.approval_status,
            "approved_at": iso_utc(current_plan.approved_at),
            "created_at": iso_utc(current_plan.created_at),
            "lines": lines_out,
        }

    evidence = (
        incident.evidence_json[0]
        if isinstance(incident.evidence_json, list) and incident.evidence_json
        else (
            _build_evidence(db, db.get(AgentAction, incident.agent_action_id))
            if incident.agent_action_id
            else None
        )
    )

    logs = db.execute(
        select(AuditLog)
        .where(AuditLog.incident_id == incident.id)
        .order_by(AuditLog.id.desc())
        .limit(20)
    ).scalars().all()

    still_owed = max(0, incident.total_owed_paise - incident.total_refunded_paise)

    return {
        "id": incident.id,
        "incident_code": incident.incident_code,
        "agent_action_id": incident.agent_action_id,
        "complaint_text": incident.complaint_text,
        "status": incident.status,
        "current_step": incident.current_step,
        "selection_mode": (incident.investigation_json or {}).get("mode", "manual_selection"),
        "detection_label": (incident.investigation_json or {}).get("badge_label"),
        "ai_cached": incident.ai_cached,
        "review_reason": incident.review_reason,
        "matched_candidate_ids": incident.matched_candidate_ids_json or [],
        "investigation": incident.investigation_json,
        "window_start": iso_utc(incident.window_start),
        "window_end": iso_utc(incident.window_end),
        "total_owed_paise": incident.total_owed_paise,
        "total_refunded_paise": incident.total_refunded_paise,
        "still_owed_paise": still_owed,
        "created_at": iso_utc(incident.created_at),
        "updated_at": iso_utc(incident.updated_at),
        "pipeline": _build_pipeline_steps(incident, current_plan),
        "evidence": evidence,
        "current_plan": plan_payload,
        "audit_logs": [
            {
                "id": log.id,
                "actor_type": log.actor_type,
                "action": log.action,
                "payload": log.payload_json,
                "created_at": iso_utc(log.created_at),
            }
            for log in logs
        ],
    }


def _apply_verified_investigation(db: Session, incident: Incident, res) -> None:
    incident.ai_cached = res.ai_cached
    incident.matched_candidate_ids_json = res.candidate_action_ids
    incident.investigation_json = {
        "mode": "ai_investigator",
        "label": "AI verified" if res.outcome == "matched" else "AI → REVIEW",
        "raw_llm_status": res.raw_llm_status,
        "reasoning": res.reasoning,
        "model_name": res.model_name,
        "cached": res.ai_cached,
        "request_hash": res.request_hash,
        "verification": res.verification_checks,
        "citations": res.citations,
    }

    if res.outcome != "matched" or res.agent_action_id is None:
        incident.agent_action_id = None
        incident.status = "needs_review"
        incident.current_step = 2
        incident.review_reason = res.review_reason
        incident.evidence_json = []
        return

    existing_other = db.execute(
        select(Incident).where(
            Incident.agent_action_id == res.agent_action_id,
            Incident.id != incident.id,
        )
    ).scalar_one_or_none()
    if existing_other is not None:
        incident.agent_action_id = None
        incident.status = "needs_review"
        incident.current_step = 2
        incident.review_reason = (
            f"AI matched an action that already belongs to incident {existing_other.incident_code}."
        )
        incident.matched_candidate_ids_json = [res.agent_action_id]
        incident.evidence_json = []
        return

    action = db.get(AgentAction, res.agent_action_id)
    window = build_error_window_from_db(db, action.id)
    evidence = _build_evidence(
        db,
        action,
        mode="ai_investigator",
        verification_checks=res.verification_checks,
    )
    incident.agent_action_id = action.id
    incident.error_type = window.error_type
    incident.affected_rule_key = window.rule_key
    incident.erroneous_rule_id = window.erroneous_rule_id
    incident.correct_rule_id = window.correct_rule_id
    incident.window_start = window.window_start
    incident.window_end = window.window_end
    incident.review_reason = None
    incident.evidence_json = [evidence]
    incident.current_step = 2
    incident.status = "investigated"


@router.get("")
def list_incidents(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    incidents = db.execute(
        select(Incident).where(Incident.pack_id == pack.id).order_by(Incident.id.desc())
    ).scalars().all()
    actions = db.execute(
        select(AgentAction)
        .where(
            AgentAction.pack_id == pack.id,
            AgentAction.action_type == "update_rule",
        )
        .order_by(AgentAction.acted_at.desc(), AgentAction.id.desc())
    ).scalars().all()

    incident_by_action = {
        inc.agent_action_id: inc.id
        for inc in incidents
        if inc.agent_action_id is not None
    }

    rule_ids = list(
        {
            rid
            for a in actions
            for rid in (a.after_rule_id, a.before_rule_id)
            if rid is not None
        }
    )
    rules_by_id = (
        {
            r.id: r
            for r in db.execute(
                select(PricingRule).where(PricingRule.id.in_(rule_ids))
            ).scalars().all()
        }
        if rule_ids
        else {}
    )
    item_ids = list({r.item_id for r in rules_by_id.values() if r.item_id is not None})
    items_by_id = (
        {
            it.id: it
            for it in db.execute(select(Item).where(Item.id.in_(item_ids))).scalars().all()
        }
        if item_ids
        else {}
    )

    action_options = []
    for a in actions:
        after_rule = rules_by_id.get(a.after_rule_id) if a.after_rule_id else None
        before_rule = rules_by_id.get(a.before_rule_id) if a.before_rule_id else None
        item_id = after_rule.item_id if after_rule else (before_rule.item_id if before_rule else None)
        item = items_by_id.get(item_id) if item_id else None
        action_options.append(
            {
                "id": a.id,
                "action_code": a.action_code,
                "summary": a.summary,
                "item_name": item.name if item else "Unknown",
                "before_price_paise": (before_rule.params_json or {}).get("unit_price_paise")
                if before_rule
                else None,
                "after_price_paise": (after_rule.params_json or {}).get("unit_price_paise")
                if after_rule
                else None,
                "claimed_approved": a.claimed_approved,
                "is_rolled_back": a.reverted_by_action_id is not None,
                "acted_at": iso_utc(a.acted_at),
                "existing_incident_id": incident_by_action.get(a.id),
            }
        )

    return {
        "incidents": [
            {
                "id": inc.id,
                "incident_code": inc.incident_code,
                "agent_action_id": inc.agent_action_id,
                "complaint_text": inc.complaint_text,
                "status": inc.status,
                "current_step": inc.current_step,
                "still_owed_paise": max(0, inc.total_owed_paise - inc.total_refunded_paise),
                "selection_mode": (inc.investigation_json or {}).get("mode", "manual_selection"),
                "detection_label": (inc.investigation_json or {}).get("badge_label"),
                "created_at": iso_utc(inc.created_at),
            }
            for inc in incidents
        ],
        "agent_actions": action_options,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    complaint = payload.complaint_text.strip()
    if not complaint:
        raise HTTPException(status_code=422, detail="Complaint text cannot be empty.")

    pack = get_active_pack(db)
    action = db.execute(
        select(AgentAction).where(
            AgentAction.id == payload.agent_action_id,
            AgentAction.pack_id == pack.id,
        )
    ).scalar_one_or_none()
    if action is None:
        raise HTTPException(status_code=404, detail="Agent action not found.")
    if action.action_type != "update_rule":
        raise HTTPException(
            status_code=400,
            detail="Select a price-change agent action (not a rollback action).",
        )

    existing = db.execute(
        select(Incident).where(Incident.agent_action_id == action.id)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"An incident ({existing.incident_code}) already exists for {action.action_code}.",
        )

    window = build_error_window_from_db(db, action.id)
    evidence = _build_evidence(db, action)
    inc_code = f"INC-{secrets.token_hex(3).upper()}"

    incident = Incident(
        pack_id=pack.id,
        incident_code=inc_code,
        agent_action_id=action.id,
        complaint_text=complaint,
        status="manual_selected",
        current_step=2,
        error_type=window.error_type,
        affected_rule_key=window.rule_key,
        erroneous_rule_id=window.erroneous_rule_id,
        correct_rule_id=window.correct_rule_id,
        window_start=window.window_start,
        window_end=window.window_end,
        evidence_json=[evidence],
        investigation_json={
            "mode": "manual_selection",
            "label": "manual selection",
            "note": "Agent action selected manually by manager (backup mode).",
        },
        ai_cached=False,
        total_owed_paise=0,
        total_refunded_paise=0,
    )
    db.add(incident)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"An incident already exists for {action.action_code}.",
        ) from exc

    record_audit_log(
        db,
        action="incident.created",
        entity_type="incident",
        entity_id=incident.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        incident_id=incident.id,
        payload={
            "incident_code": inc_code,
            "agent_action_id": action.id,
            "mode": "manual_selection",
        },
    )
    db.commit()
    return _serialize_snapshot(db, incident)


@router.post("/investigate", status_code=status.HTTP_201_CREATED)
def create_and_investigate_incident(
    payload: IncidentInvestigateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    complaint = payload.complaint_text.strip()
    if not complaint:
        raise HTTPException(status_code=422, detail="Complaint text cannot be empty.")

    pack = get_active_pack(db)
    inc_code = f"INC-{secrets.token_hex(3).upper()}"
    incident = Incident(
        pack_id=pack.id,
        incident_code=inc_code,
        agent_action_id=None,
        complaint_text=complaint,
        status="investigating",
        current_step=2,
        ai_cached=False,
        total_owed_paise=0,
        total_refunded_paise=0,
    )
    db.add(incident)
    db.flush()

    res = investigate_complaint(db, pack_id=pack.id, complaint_text=complaint)
    _apply_verified_investigation(db, incident, res)

    record_audit_log(
        db,
        action="incident.investigated",
        entity_type="incident",
        entity_id=incident.id,
        actor_type="ai_investigator",
        actor_label=res.model_name or "unavailable",
        pack_id=pack.id,
        incident_id=incident.id,
        payload={
            "outcome": res.outcome,
            "raw_llm_status": res.raw_llm_status,
            "agent_action_id": incident.agent_action_id,
            "cached": res.ai_cached,
            "verification": res.verification_checks,
        },
    )
    db.commit()
    return _serialize_snapshot(db, incident)


@router.post("/{incident_id}/investigate")
def rerun_investigate(incident_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")

    res = investigate_complaint(db, pack_id=pack.id, complaint_text=incident.complaint_text)
    _apply_verified_investigation(db, incident, res)

    record_audit_log(
        db,
        action="incident.reinvestigated",
        entity_type="incident",
        entity_id=incident.id,
        actor_type="ai_investigator",
        actor_label=res.model_name or "unavailable",
        pack_id=pack.id,
        incident_id=incident.id,
        payload={
            "outcome": res.outcome,
            "agent_action_id": incident.agent_action_id,
            "cached": res.ai_cached,
        },
    )
    db.commit()
    return _serialize_snapshot(db, incident)


@router.post("/{incident_id}/select-action")
def attach_manual_action(
    incident_id: int, payload: IncidentSelectActionRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")

    action = db.execute(
        select(AgentAction).where(
            AgentAction.id == payload.agent_action_id, AgentAction.pack_id == pack.id
        )
    ).scalar_one_or_none()
    if action is None or action.action_type != "update_rule":
        raise HTTPException(status_code=404, detail="Price-change agent action not found.")

    existing = db.execute(
        select(Incident).where(
            Incident.agent_action_id == action.id, Incident.id != incident.id
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"An incident ({existing.incident_code}) already exists for {action.action_code}.",
        )

    window = build_error_window_from_db(db, action.id)
    evidence = _build_evidence(db, action, mode="manual_selection")
    incident.agent_action_id = action.id
    incident.error_type = window.error_type
    incident.affected_rule_key = window.rule_key
    incident.erroneous_rule_id = window.erroneous_rule_id
    incident.correct_rule_id = window.correct_rule_id
    incident.window_start = window.window_start
    incident.window_end = window.window_end
    incident.review_reason = None
    incident.evidence_json = [evidence]
    incident.investigation_json = {
        "mode": "manual_selection",
        "label": "manual selection",
        "note": "Action selected manually by manager (backup override).",
    }
    incident.ai_cached = False
    incident.status = "manual_selected"
    incident.current_step = 2

    record_audit_log(
        db,
        action="incident.manual_selected",
        entity_type="incident",
        entity_id=incident.id,
        actor_type="manager",
        actor_label="manager",
        pack_id=pack.id,
        incident_id=incident.id,
        payload={"agent_action_id": action.id},
    )
    db.commit()
    return _serialize_snapshot(db, incident)


@router.get("/{incident_id}")
def get_incident(incident_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return _serialize_snapshot(db, incident)


@router.post("/{incident_id}/trace")
def run_trace(incident_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    if incident.agent_action_id is None:
        raise HTTPException(status_code=409, detail="Incident has no selected agent action.")

    window = build_error_window_from_db(db, incident.agent_action_id)
    orders = load_pack_order_snapshots(db, pack.id)
    orders_by_id = {o.order_id: o for o in orders}
    traces = trace_orders(window, orders)

    db.execute(
        update(RefundPlan)
        .where(RefundPlan.incident_id == incident.id, RefundPlan.is_current.is_(True))
        .values(is_current=False)
    )
    next_ver = (
        db.execute(
            select(func.max(RefundPlan.plan_version)).where(
                RefundPlan.incident_id == incident.id
            )
        ).scalar()
        or 0
    ) + 1

    plan = RefundPlan(
        incident_id=incident.id,
        plan_version=next_ver,
        status="traced",
        plan_hash=None,
        affected_count=sum(1 for t in traces if t.disposition == "affected"),
        excluded_count=sum(1 for t in traces if t.disposition == "excluded"),
        review_count=sum(1 for t in traces if t.disposition == "review"),
        is_current=True,
    )
    db.add(plan)
    db.flush()

    for t in traces:
        order = orders_by_id[t.order_id]
        db.add(
            RefundPlanLine(
                plan_id=plan.id,
                order_id=t.order_id,
                order_item_id=t.order_item_id,
                dedup_key=t.dedup_key,
                customer_id=order.customer_id,
                disposition=t.disposition,
                reason_code=t.reason_code,
                reason_text=t.reason_text,
                paid_paise=order.paid_paise,
                correct_total_paise=order.paid_paise,
                previous_refunded_paise=0,
                refundable_balance_paise=0,
                calculated_refund_paise=0,
                breakdown_json=[
                    {
                        "label": "Trace classification",
                        "amount_paise": 0,
                        "detail": f"{t.reason_text} Run Step 4 (Calculate) to compute exact refund paise.",
                    }
                ],
            )
        )

    incident.window_start = window.window_start
    incident.window_end = window.window_end
    incident.current_step = 3
    incident.status = "traced"
    incident.total_owed_paise = 0

    record_audit_log(
        db,
        action="incident.traced",
        entity_type="refund_plan",
        entity_id=plan.id,
        actor_type="system",
        actor_label="tracer",
        pack_id=pack.id,
        incident_id=incident.id,
        payload={
            "plan_version": next_ver,
            "affected": plan.affected_count,
            "excluded": plan.excluded_count,
            "review": plan.review_count,
        },
    )
    db.commit()
    return _serialize_snapshot(db, incident)


@router.post("/{incident_id}/plan")
def run_plan(incident_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    if incident.agent_action_id is None:
        raise HTTPException(status_code=409, detail="Incident has no selected agent action.")

    window = build_error_window_from_db(db, incident.agent_action_id)
    orders = load_pack_order_snapshots(db, pack.id)
    traces = trace_orders(window, orders)
    result = build_refund_plan(window, orders, traces)

    db.execute(
        update(RefundPlan)
        .where(RefundPlan.incident_id == incident.id, RefundPlan.is_current.is_(True))
        .values(is_current=False)
    )
    next_ver = (
        db.execute(
            select(func.max(RefundPlan.plan_version)).where(
                RefundPlan.incident_id == incident.id
            )
        ).scalar()
        or 0
    ) + 1

    plan = RefundPlan(
        incident_id=incident.id,
        plan_version=next_ver,
        status="planned",
        plan_hash=result.plan_hash,
        total_paid_paise=result.total_paid_paise,
        total_correct_paise=result.total_correct_paise,
        total_previous_refunded_paise=result.total_previous_refunded_paise,
        total_refund_paise=result.total_refund_paise,
        affected_count=result.affected_count,
        excluded_count=result.excluded_count,
        review_count=result.review_count,
        is_current=True,
    )
    db.add(plan)
    db.flush()

    for line in result.lines:
        db.add(
            RefundPlanLine(
                plan_id=plan.id,
                order_id=line.order_id,
                order_item_id=line.order_item_id,
                dedup_key=line.dedup_key,
                customer_id=line.customer_id,
                disposition=line.disposition,
                reason_code=line.reason_code,
                reason_text=line.reason_text,
                paid_paise=line.paid_paise,
                correct_total_paise=line.correct_total_paise,
                previous_refunded_paise=line.previous_refunded_paise,
                refundable_balance_paise=line.refundable_balance_paise,
                calculated_refund_paise=line.calculated_refund_paise,
                breakdown_json=line.breakdown,
            )
        )

    incident.window_start = window.window_start
    incident.window_end = window.window_end
    incident.current_step = 4
    incident.total_owed_paise = result.total_refund_paise
    if result.review_count > 0:
        incident.status = "needs_review"
    elif result.total_refund_paise == 0:
        incident.status = "no_owed"
    else:
        incident.status = "planned"

    record_audit_log(
        db,
        action="incident.planned",
        entity_type="refund_plan",
        entity_id=plan.id,
        actor_type="system",
        actor_label="planner",
        pack_id=pack.id,
        incident_id=incident.id,
        payload={
            "plan_version": next_ver,
            "plan_hash": result.plan_hash,
            "total_refund_paise": result.total_refund_paise,
            "affected": result.affected_count,
            "excluded": result.excluded_count,
            "review": result.review_count,
        },
    )
    db.commit()
    return _serialize_snapshot(db, incident)


@router.post("/{incident_id}/audit")
def run_audit(incident_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    if incident.agent_action_id is None:
        raise HTTPException(status_code=409, detail="Incident has no selected agent action.")

    plan = db.execute(
        select(RefundPlan)
        .where(
            RefundPlan.incident_id == incident.id,
            RefundPlan.is_current.is_(True),
            RefundPlan.status == "planned",
        )
        .order_by(RefundPlan.plan_version.desc())
    ).scalars().first()
    if plan is None:
        raise HTTPException(
            status_code=409, detail="Calculate the refund plan (Step 4) before auditing."
        )

    code_audit = audit_plan_math(db, plan=plan, agent_action_id=incident.agent_action_id)
    evidence = (
        incident.evidence_json[0]
        if isinstance(incident.evidence_json, list) and incident.evidence_json
        else _build_evidence(db, db.get(AgentAction, incident.agent_action_id))
    )
    llm_audit = run_llm_audit_challenge(
        db,
        complaint_text=incident.complaint_text,
        evidence=evidence,
        plan_summary={
            "plan_version": plan.plan_version,
            "affected_count": plan.affected_count,
            "excluded_count": plan.excluded_count,
            "review_count": plan.review_count,
            "total_paid_paise": plan.total_paid_paise,
            "total_correct_paise": plan.total_correct_paise,
            "total_previous_refunded_paise": plan.total_previous_refunded_paise,
            "total_refund_paise": plan.total_refund_paise,
            "code_verdict": code_audit.verdict,
        },
    )
    final_verdict = combine_audit_verdicts(code_audit.verdict, llm_audit.verdict)

    plan.audit_code_verdict = code_audit.verdict
    plan.audit_recomputed_total_paise = code_audit.recomputed_total_paise
    plan.audit_discrepancies_json = code_audit.discrepancies
    plan.audit_llm_verdict = llm_audit.verdict
    plan.audit_llm_challenges_json = llm_audit.challenges
    plan.audit_llm_cached = llm_audit.cached
    plan.audit_verdict = final_verdict
    plan.audited_at = utcnow()

    incident.current_step = 5
    incident.status = (
        "audited"
        if final_verdict == "PASS"
        else ("rejected" if final_verdict == "REJECT" else "needs_review")
    )
    if llm_audit.cached:
        incident.ai_cached = True

    record_audit_log(
        db,
        action="incident.audited",
        entity_type="refund_plan",
        entity_id=plan.id,
        actor_type="ai_auditor",
        actor_label=llm_audit.model_name or "code_only",
        pack_id=pack.id,
        incident_id=incident.id,
        payload={
            "code_verdict": code_audit.verdict,
            "llm_verdict": llm_audit.verdict,
            "final_verdict": final_verdict,
            "hash_valid": code_audit.hash_valid,
            "llm_cached": llm_audit.cached,
        },
    )
    db.commit()
    return _serialize_snapshot(db, incident)


@router.post("/{incident_id}/approve")
def approve_incident(
    incident_id: int, payload: IncidentApproveRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")

    plan = db.execute(
        select(RefundPlan).where(
            RefundPlan.id == payload.plan_id,
            RefundPlan.incident_id == incident.id,
        )
    ).scalar_one_or_none()
    if plan is None:
        raise HTTPException(status_code=404, detail="Refund plan not found.")

    try:
        approve_refund_plan(
            db,
            incident=incident,
            plan=plan,
            plan_hash_from_client=payload.plan_hash,
            approver_label=payload.approver_label,
        )
    except ExecutionBlockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return _serialize_snapshot(db, incident)


@router.post("/{incident_id}/execute")
def execute_incident_refunds(
    incident_id: int, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id, Incident.pack_id == pack.id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")

    plan = db.execute(
        select(RefundPlan)
        .where(RefundPlan.incident_id == incident.id, RefundPlan.is_current.is_(True))
        .order_by(RefundPlan.plan_version.desc())
    ).scalars().first()
    if plan is None:
        raise HTTPException(status_code=404, detail="No refund plan found.")

    try:
        exec_summary = execute_approved_refunds(db, incident=incident, plan=plan)
    except ExecutionBlockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    snap = _serialize_snapshot(db, incident)
    snap["execution"] = exec_summary
    return snap
