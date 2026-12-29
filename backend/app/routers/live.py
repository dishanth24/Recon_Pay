from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import require_manager_pin
from app.db import get_db
from app.models.incident import Incident, RefundPlan
from app.schemas.api import (
    IncidentApproveRequest,
    LiveStep1ApproveRequest,
    LiveStep3BuyRequest,
)
from app.services.executor import (
    ExecutionBlockedError,
    approve_refund_plan,
    execute_approved_refunds,
)
from app.services.live_detection import (
    approve_parent_price,
    create_live_customer_order,
    fix_live_variant_price,
    get_live_state,
    rerun_live_audit,
    reset_live_demo,
    trigger_variant_glitch,
)
from app.services.rules import get_active_pack

router = APIRouter(
    prefix="/api/v1/live",
    tags=["live"],
    dependencies=[Depends(require_manager_pin)],
)


@router.get("/state")
def live_state(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    return get_live_state(db, pack)


@router.post("/step1-approve")
def live_step1_approve(
    payload: LiveStep1ApproveRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    try:
        return approve_parent_price(
            db,
            pack=pack,
            price_rs=payload.price_rs,
            approver_label=payload.approver_label,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/step2-glitch", status_code=status.HTTP_201_CREATED)
def live_step2_glitch(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    try:
        return trigger_variant_glitch(db, pack=pack)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/step3-buy", status_code=status.HTTP_201_CREATED)
def live_step3_buy(
    payload: LiveStep3BuyRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    try:
        return create_live_customer_order(
            db,
            pack=pack,
            customer_name=payload.customer_name,
            quantity=payload.quantity,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/step3-fix-price")
def live_step3_fix_price(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    try:
        return fix_live_variant_price(db, pack=pack)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/step4-audit")
def live_step4_audit(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    try:
        return rerun_live_audit(db, pack=pack)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/step4-approve")
def live_step4_approve(
    payload: IncidentApproveRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    pack = get_active_pack(db)
    state = get_live_state(db, pack)
    inc_data = state.get("incident")
    if not inc_data:
        raise HTTPException(status_code=404, detail="No active Live Detection incident.")
    incident = db.get(Incident, int(inc_data["id"]))
    plan = db.get(RefundPlan, payload.plan_id)
    if incident is None or plan is None or plan.incident_id != incident.id:
        raise HTTPException(status_code=404, detail="Refund plan not found.")
    if plan.total_refund_paise <= 0 or plan.affected_count <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No customers affected yet. Nothing to approve.",
        )
    try:
        approve_refund_plan(
            db,
            incident=incident,
            plan=plan,
            plan_hash_from_client=payload.plan_hash,
            approver_label=payload.approver_label,
        )
    except ExecutionBlockedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return get_live_state(db, pack)


@router.post("/step4-refund")
def live_step4_refund(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    state = get_live_state(db, pack)
    inc_data = state.get("incident")
    if not inc_data or not inc_data.get("current_plan"):
        raise HTTPException(status_code=404, detail="No refund plan ready.")
    plan_data = inc_data["current_plan"]
    if plan_data["total_refund_paise"] <= 0 or plan_data["affected_count"] <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No customers affected yet. Cannot complete a ₹0 refund.",
        )

    incident = db.get(Incident, int(inc_data["id"]))
    plan = db.get(RefundPlan, int(plan_data["id"]))
    if incident is None or plan is None:
        raise HTTPException(status_code=404, detail="Incident or plan missing.")
    try:
        exec_summary = execute_approved_refunds(db, incident=incident, plan=plan)
    except ExecutionBlockedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    updated = get_live_state(db, pack)
    updated["execution"] = exec_summary
    return updated


@router.post("/reset")
def live_reset(db: Session = Depends(get_db)) -> dict[str, Any]:
    pack = get_active_pack(db)
    return reset_live_demo(db, pack=pack)
