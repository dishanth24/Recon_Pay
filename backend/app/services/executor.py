"""Safe approval and idempotent refund execution (Steps 6, 7, 8).

Enforces:
- Server-verified Manager PIN (checked at router)
- audit_verdict == "PASS"
- Recomputed plan_hash matches stored plan_hash AND approved_plan_hash
- Non-null agent_action_id on every reconpay_executor payout (Rule 14)
- Live balance / cancellation recheck at execution time
- Double-click and cross-incident idempotency via DB unique constraints
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.engine.auditor_math import audit_plan_math, recompute_plan_hash_from_db
from app.models.catalog import utcnow
from app.models.incident import Incident, RefundPayout, RefundPlan, RefundPlanLine
from app.models.order import Customer, Order, OrderPayment
from app.services.audit_log import record_audit_log


class ExecutionBlockedError(RuntimeError):
    """Raised when approval or execution preconditions fail (HTTP 409)."""


def approve_refund_plan(
    db: Session,
    *,
    incident: Incident,
    plan: RefundPlan,
    plan_hash_from_client: str,
    approver_label: str = "manager",
) -> RefundPlan:
    if incident.agent_action_id is None:
        raise ExecutionBlockedError("Incident has no linked agent action.")
    if not plan.is_current or plan.status != "planned":
        raise ExecutionBlockedError("Only the current calculated plan can be approved.")
    if plan.audit_verdict != "PASS":
        raise ExecutionBlockedError(
            f"Cannot approve plan with audit verdict '{plan.audit_verdict or 'UNAUDITED'}'."
        )

    recomputed_hash = recompute_plan_hash_from_db(db, plan, incident.agent_action_id)
    if (
        not plan.plan_hash
        or recomputed_hash != plan.plan_hash
        or plan_hash_from_client.strip() != plan.plan_hash
    ):
        raise ExecutionBlockedError(
            "Plan hash mismatch — plan has changed since it was audited. Recalculate and re-audit."
        )

    if plan.approval_status == "executed":
        raise ExecutionBlockedError("This plan has already been executed.")

    plan.approved_plan_hash = plan.plan_hash
    plan.approved_amount_paise = plan.total_refund_paise
    plan.approver_label = approver_label.strip() or "manager"
    plan.pin_verified = True
    plan.approval_status = "active"
    plan.approved_at = utcnow()

    incident.current_step = 6
    incident.status = "approved"

    record_audit_log(
        db,
        action="plan.approved",
        entity_type="refund_plan",
        entity_id=plan.id,
        actor_type="manager",
        actor_label=plan.approver_label,
        pack_id=incident.pack_id,
        incident_id=incident.id,
        payload={
            "plan_version": plan.plan_version,
            "approved_plan_hash": plan.approved_plan_hash,
            "approved_amount_paise": plan.approved_amount_paise,
            "pin_verified": True,
        },
    )
    db.commit()
    return plan


def execute_approved_refunds(
    db: Session,
    *,
    incident: Incident,
    plan: RefundPlan,
) -> dict[str, Any]:
    if incident.agent_action_id is None:
        raise ExecutionBlockedError("Cannot execute refund without a non-null agent_action_id.")
    if not plan.is_current:
        raise ExecutionBlockedError("This plan is no longer current. Re-approve the latest plan.")
    if plan.audit_verdict != "PASS":
        raise ExecutionBlockedError("Plan audit verdict must be PASS before execution.")
    if not plan.pin_verified or plan.approval_status not in {"active", "executed"}:
        raise ExecutionBlockedError("Plan requires manager PIN approval before execution.")

    # Verify plan hash has NOT been tampered with since approval.
    recomputed_hash = recompute_plan_hash_from_db(db, plan, incident.agent_action_id)
    if (
        not plan.plan_hash
        or recomputed_hash != plan.plan_hash
        or plan.approved_plan_hash != plan.plan_hash
    ):
        plan.approval_status = "invalidated_plan_changed"
        incident.status = "needs_review"
        db.commit()
        raise ExecutionBlockedError(
            "Plan changed or was tampered with after approval. Approval invalidated."
        )

    # Idempotent fast path if already executed (safe double click!).
    if plan.approval_status == "executed":
        total_refunded = db.execute(
            select(func.coalesce(func.sum(RefundPayout.amount_paise), 0)).where(
                RefundPayout.incident_id == incident.id,
                RefundPayout.source == "reconpay_executor",
                RefundPayout.status == "completed",
            )
        ).scalar() or 0
        incident.total_refunded_paise = int(total_refunded)
        db.commit()
        return {
            "already_executed": True,
            "paid_count": 0,
            "skipped_count": 0,
            "total_paid_now_paise": 0,
            "total_refunded_paise": int(total_refunded),
        }

    # Live recheck using independent code auditor before disbursing a single paisa.
    recheck = audit_plan_math(db, plan=plan, agent_action_id=incident.agent_action_id)
    if recheck.verdict != "PASS":
        plan.approval_status = "invalidated_plan_changed"
        plan.audit_verdict = recheck.verdict
        plan.audit_code_verdict = recheck.verdict
        plan.audit_discrepancies_json = recheck.discrepancies
        incident.status = "rejected" if recheck.verdict == "REJECT" else "needs_review"
        db.commit()
        raise ExecutionBlockedError(
            "Live pre-execution recheck failed (data changed since approval). Re-plan and re-approve."
        )

    payable_lines = db.execute(
        select(RefundPlanLine)
        .where(
            RefundPlanLine.plan_id == plan.id,
            RefundPlanLine.disposition == "affected",
            RefundPlanLine.calculated_refund_paise > 0,
        )
        .order_by(RefundPlanLine.order_id, RefundPlanLine.id)
    ).scalars().all()

    paid_count = 0
    skipped_count = 0
    total_paid_now = 0
    now = utcnow()

    for line in payable_lines:
        # Check if already refunded for this incident OR this agent action (double-click / cross-incident).
        existing = db.execute(
            select(RefundPayout.id).where(
                RefundPayout.agent_action_id == incident.agent_action_id,
                RefundPayout.dedup_key == line.dedup_key,
                RefundPayout.source == "reconpay_executor",
            )
        ).first()
        if existing is not None:
            skipped_count += 1
            continue

        order = db.get(Order, line.order_id)
        if order is None or order.status == "cancelled":
            skipped_count += 1
            continue

        captured = db.execute(
            select(func.coalesce(func.sum(OrderPayment.amount_paise), 0)).where(
                OrderPayment.order_id == order.id,
                OrderPayment.status == "captured",
            )
        ).scalar() or 0
        all_done = db.execute(
            select(func.coalesce(func.sum(RefundPayout.amount_paise), 0)).where(
                RefundPayout.order_id == order.id,
                RefundPayout.status == "completed",
            )
        ).scalar() or 0
        rem_balance = max(0, int(captured) - int(all_done))
        if line.calculated_refund_paise > rem_balance:
            skipped_count += 1
            continue

        payout = RefundPayout(
            pack_id=incident.pack_id,
            incident_id=incident.id,
            agent_action_id=incident.agent_action_id,  # Guaranteed non-null (Rule 14)
            plan_id=plan.id,
            order_id=order.id,
            order_item_id=line.order_item_id,
            order_payment_id=line.order_payment_id,
            customer_id=line.customer_id,
            dedup_key=line.dedup_key,
            source="reconpay_executor",
            applies_to_error=True,
            amount_paise=line.calculated_refund_paise,
            status="completed",
            reason=f"ReconPay refund ({incident.incident_code}): {line.reason_text}",
            executed_at=now,
        )
        try:
            with db.begin_nested():
                db.add(payout)
                db.flush()
                customer = db.get(Customer, line.customer_id)
                if customer is not None:
                    customer.wallet_balance_paise += line.calculated_refund_paise
                if int(all_done) + line.calculated_refund_paise >= int(captured):
                    order.status = "refunded"
                else:
                    order.status = "partially_refunded"
            paid_count += 1
            total_paid_now += line.calculated_refund_paise
        except IntegrityError:
            # DB unique constraint blocked duplicate payment cleanly.
            skipped_count += 1

    total_refunded = db.execute(
        select(func.coalesce(func.sum(RefundPayout.amount_paise), 0)).where(
            RefundPayout.incident_id == incident.id,
            RefundPayout.source == "reconpay_executor",
            RefundPayout.status == "completed",
        )
    ).scalar() or 0

    plan.approval_status = "executed"
    incident.total_refunded_paise = int(total_refunded)
    incident.current_step = 8
    incident.status = "completed"

    record_audit_log(
        db,
        action="refund.executed",
        entity_type="incident",
        entity_id=incident.id,
        actor_type="system",
        actor_label="executor",
        pack_id=incident.pack_id,
        incident_id=incident.id,
        payload={
            "plan_id": plan.id,
            "plan_hash": plan.plan_hash,
            "paid_count": paid_count,
            "skipped_count": skipped_count,
            "total_paid_now_paise": total_paid_now,
            "total_refunded_paise": int(total_refunded),
        },
    )
    db.commit()

    return {
        "already_executed": False,
        "paid_count": paid_count,
        "skipped_count": skipped_count,
        "total_paid_now_paise": total_paid_now,
        "total_refunded_paise": int(total_refunded),
    }
