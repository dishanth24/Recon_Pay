import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status

from app.config import get_settings
from app.engine.money import line_subtotal_paise

CART_TTL_HOURS = 24


def _require_signing_secret() -> bytes:
    secret = get_settings().cart_signing_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cart signing secret is not configured on the server.",
        )
    return secret.encode("utf-8")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(raw: str) -> bytes:
    padding = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode((raw + padding).encode("ascii"))


def sign_cart_payload(payload: dict[str, Any]) -> str:
    secret = _require_signing_secret()
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    encoded = _b64url_encode(canonical)
    sig = hmac.new(secret, encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64url_encode(sig)}"


def verify_cart_token(token: str) -> dict[str, Any]:
    secret = _require_signing_secret()
    if not token or token.count(".") != 1:
        raise ValueError("Malformed saved cart token.")
    encoded, provided_sig = token.split(".", 1)
    if not encoded or not provided_sig:
        raise ValueError("Malformed saved cart token.")

    expected_sig = _b64url_encode(
        hmac.new(secret, encoded.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(provided_sig.encode("ascii"), expected_sig.encode("ascii")):
        raise ValueError("Saved cart signature check failed (possible tampering).")

    try:
        payload = json.loads(_b64url_decode(encoded).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Could not decode saved cart payload.") from exc

    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise ValueError("Unsupported saved cart version.")

    for key in ("jti", "pack_slug", "pricing_snapshot_at", "expires_at", "items"):
        if key not in payload:
            raise ValueError(f"Saved cart missing required field: {key}.")

    try:
        expires_at = datetime.fromisoformat(payload["expires_at"].replace("Z", "+00:00"))
    except Exception as exc:
        raise ValueError("Invalid saved cart expiry timestamp.") from exc

    if datetime.now(timezone.utc) > expires_at:
        raise ValueError("Saved cart has expired. Please save a new cart.")

    items = payload["items"]
    if not isinstance(items, list) or not items:
        raise ValueError("Saved cart contains no items.")

    for line in items:
        if not isinstance(line, dict):
            raise ValueError("Invalid saved cart line.")
        qty = line.get("quantity_milli")
        price = line.get("unit_price_paise")
        sub = line.get("line_subtotal_paise")
        if (
            not isinstance(qty, int)
            or not isinstance(price, int)
            or not isinstance(sub, int)
            or qty <= 0
            or price < 0
            or line_subtotal_paise(price, qty) != sub
        ):
            raise ValueError("Saved cart line totals failed integrity verification.")

    return payload


def build_signed_cart_expiry(now_utc: datetime) -> str:
    return (now_utc + timedelta(hours=CART_TTL_HOURS)).isoformat() + "Z"
