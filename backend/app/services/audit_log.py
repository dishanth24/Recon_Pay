from typing import Any

from sqlalchemy.orm import Session

from app.models.system import AuditLog


def record_audit_log(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: str | int,
    actor_type: str = "system",
    actor_label: str = "",
    pack_id: int | None = None,
    incident_id: int | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        pack_id=pack_id,
        incident_id=incident_id,
        actor_type=actor_type,
        actor_label=actor_label,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        payload_json=payload or {},
    )
    db.add(entry)
    return entry
