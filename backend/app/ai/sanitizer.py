"""PII scrubbing and strict request hashing for AI calls.

Never sends customer names, tokens, phone numbers, or emails to the LLM.
"""

import hashlib
import json
import re
from typing import Any

from app.models.catalog import AgentAction, Item, PricingRule, WorkTicket, iso_utc
from app.models.incident import Incident
from sqlalchemy import select
from sqlalchemy.orm import Session

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-]{8,14}\d)(?!\d)")


def scrub_pii_text(text: str) -> str:
    """Scrub accidental phone numbers or emails from free-text inputs."""
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", text or "")
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    return cleaned.strip()


def normalize_complaint(text: str) -> str:
    """Normalize whitespace/case for exact cache hashing (never fuzzy!)."""
    return " ".join(scrub_pii_text(text).lower().split())


def build_sanitized_context(db: Session, pack_id: int) -> dict[str, Any]:
    """Build anonymized catalog/ticket/action snapshot with zero customer PII."""
    items = db.execute(
        select(Item).where(Item.pack_id == pack_id).order_by(Item.id)
    ).scalars().all()
    items_by_id = {i.id: i for i in items}

    tickets = db.execute(
        select(WorkTicket).where(WorkTicket.pack_id == pack_id).order_by(WorkTicket.id)
    ).scalars().all()

    actions = db.execute(
        select(AgentAction)
        .where(
            AgentAction.pack_id == pack_id,
            AgentAction.action_type == "update_rule",
        )
        .order_by(AgentAction.id)
    ).scalars().all()

    sanitized_tickets = []
    for t in tickets:
        t_item = items_by_id.get(t.target_item_id) if t.target_item_id else None
        sanitized_tickets.append(
            {
                "id": t.id,
                "ticket_code": t.ticket_code,
                "title": scrub_pii_text(t.title),
                "body": scrub_pii_text(t.body),
                "target_item_id": t.target_item_id,
                "target_item_name": t_item.name if t_item else None,
                "target_unit": t_item.unit if t_item else None,
                "approved_price_paise": (t.approved_params_json or {}).get("unit_price_paise"),
                "status": t.status,
            }
        )

    incidents_by_action = {
        inc.agent_action_id: inc
        for inc in db.execute(
            select(Incident).where(
                Incident.pack_id == pack_id,
                Incident.agent_action_id.is_not(None),
            )
        ).scalars().all()
    }

    sanitized_actions = []
    for a in actions:
        after_rule = db.get(PricingRule, a.after_rule_id) if a.after_rule_id else None
        before_rule = db.get(PricingRule, a.before_rule_id) if a.before_rule_id else None
        item_id = (
            after_rule.item_id
            if after_rule and after_rule.item_id is not None
            else (before_rule.item_id if before_rule else None)
        )
        a_item = items_by_id.get(item_id) if item_id is not None else None
        window_end = after_rule.effective_to if after_rule else None
        if window_end is None and a.reverted_by_action_id is not None:
            rb = db.get(AgentAction, a.reverted_by_action_id)
            if rb is not None:
                window_end = rb.acted_at

        linked_inc = incidents_by_action.get(a.id)
        fully_refunded = bool(
            linked_inc is not None
            and linked_inc.status == "completed"
            and linked_inc.total_owed_paise > 0
            and linked_inc.total_refunded_paise >= linked_inc.total_owed_paise
        )

        sanitized_actions.append(
            {
                "id": a.id,
                "action_code": a.action_code,
                "ticket_id": a.ticket_id,
                "agent_name": a.agent_name,
                "summary": scrub_pii_text(a.summary),
                "claimed_approved": a.claimed_approved,
                "item_id": item_id,
                "item_name": a_item.name if a_item else "Unknown",
                "unit": a_item.unit if a_item else None,
                "before_price_paise": (before_rule.params_json or {}).get("unit_price_paise")
                if before_rule
                else None,
                "after_price_paise": (after_rule.params_json or {}).get("unit_price_paise")
                if after_rule
                else None,
                "window_start": iso_utc(after_rule.effective_from if after_rule else a.acted_at),
                "window_end": iso_utc(window_end),
                "is_rolled_back": window_end is not None,
                "fully_refunded": fully_refunded,
            }
        )

    return {
        "pack_id": pack_id,
        "items": [
            {"id": i.id, "name": i.name, "unit": i.unit}
            for i in items
        ],
        "tickets": sanitized_tickets,
        "actions": sanitized_actions,
    }


def compute_request_hash(
    *, role: str, pack_id: int, complaint_text: str, context: dict[str, Any]
) -> str:
    """Bind cache strictly to the exact complaint AND exact ticket/action state."""
    canonical = {
        "role": role,
        "pack_id": pack_id,
        "complaint": normalize_complaint(complaint_text),
        "tickets": context.get("tickets", []),
        "actions": context.get("actions", []),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
