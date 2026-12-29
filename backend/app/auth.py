import hmac

from fastapi import Header, HTTPException, status

from app.config import get_settings


def require_manager_pin(
    x_manager_pin: str | None = Header(default=None, alias="X-Manager-Pin"),
) -> str:
    """Verify the server-side Manager PIN via constant-time comparison.

    Never accepts the PIN via query string and never logs or echoes it.
    """
    expected = get_settings().manager_pin.strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Manager PIN is not configured on the server.",
        )

    provided = (x_manager_pin or "").strip()
    if not provided or not hmac.compare_digest(
        provided.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Manager PIN.",
        )

    return "manager"
