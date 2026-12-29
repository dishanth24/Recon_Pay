"""Single Gemini API provider with retry, backup model, timeout, and exact-hash cache fallback.

On HTTP 503 or timeout:
  1. Retry once on the primary GEMINI_MODEL.
  2. If still failing, try GEMINI_BACKUP_MODEL (default: gemini-3.6-flash).
  3. If still failing, check exact-hash ai_cache; else raise AIUnavailableError (-> REVIEW).

Never prints or leaks GEMINI_API_KEY.
Never serves a cached answer for a different complaint or action snapshot.
"""

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.system import AICache


class AIUnavailableError(RuntimeError):
    """Raised when live Gemini fails/times out AND no exact cache entry exists."""


class TransientGeminiError(RuntimeError):
    """Retryable error (HTTP 503 or timeout)."""


@dataclass(frozen=True)
class AIProviderResult:
    data: dict[str, Any]
    cached: bool
    model_name: str


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("LLM response must be a JSON object.")
    return parsed


def _call_gemini_rest(
    *,
    system_instruction: str,
    user_prompt: str,
    api_key: str,
    model: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            response = client.post(url, headers=headers, json=payload)
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise TransientGeminiError(f"Timeout contacting {model}.") from exc

    if response.status_code == 503:
        raise TransientGeminiError(f"Gemini API returned HTTP 503 on {model}.")
    if response.status_code != 200:
        raise RuntimeError(f"Gemini API returned HTTP {response.status_code}.")

    body = response.json()
    candidates = body.get("candidates") or []
    if not candidates:
        raise ValueError("Gemini API returned no candidates.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    if not parts or "text" not in parts[0]:
        raise ValueError("Gemini API returned empty content.")
    return _extract_json_object(parts[0]["text"])


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, (TransientGeminiError, httpx.TimeoutException, TimeoutError)):
        return True
    msg = str(exc)
    return "HTTP 503" in msg or "timed out" in msg.lower()


def _get_exact_cached(db: Session, *, role: str, request_hash: str) -> AICache | None:
    return db.execute(
        select(AICache)
        .where(AICache.role == role, AICache.request_hash == request_hash)
        .order_by(AICache.id.desc())
    ).scalars().first()


def _save_cache(
    db: Session,
    *,
    role: str,
    request_hash: str,
    model_name: str,
    response_json: dict[str, Any],
) -> None:
    existing = _get_exact_cached(db, role=role, request_hash=request_hash)
    if existing is not None:
        existing.model_name = model_name
        existing.response_json = response_json
        existing.is_seed_fallback = False
    else:
        db.add(
            AICache(
                role=role,
                request_hash=request_hash,
                model_name=model_name,
                response_json=response_json,
                is_seed_fallback=False,
            )
        )
    db.flush()


def generate_json_with_cache(
    db: Session,
    *,
    role: str,
    request_hash: str,
    system_instruction: str,
    user_prompt: str,
) -> AIProviderResult:
    """Call Gemini with retry once + backup model on 503/timeout, then exact-hash cache."""
    settings = get_settings()
    api_key = settings.gemini_api_key.strip()
    primary_model = settings.gemini_model.strip()
    backup_model = settings.gemini_backup_model.strip()
    per_call_timeout = max(1.0, float(settings.ai_timeout_seconds))
    total_budget = max(1.5, float(settings.ai_total_budget_seconds))
    deadline = time.monotonic() + total_budget

    last_error: str | None = None
    if api_key and primary_model:
        # Attempt sequence: primary, retry primary once on 503/timeout, then backup model.
        attempts = [primary_model, primary_model]
        if backup_model and backup_model != primary_model:
            attempts.append(backup_model)

        for idx, model_name in enumerate(attempts):
            remaining = deadline - time.monotonic()
            if remaining < 1.0:
                last_error = f"Total AI time budget ({total_budget:.1f}s) exhausted."
                break
            timeout = min(per_call_timeout, remaining)
            try:
                data = _call_gemini_rest(
                    system_instruction=system_instruction,
                    user_prompt=user_prompt,
                    api_key=api_key,
                    model=model_name,
                    timeout_seconds=timeout,
                )
                _save_cache(
                    db,
                    role=role,
                    request_hash=request_hash,
                    model_name=model_name,
                    response_json=data,
                )
                return AIProviderResult(data=data, cached=False, model_name=model_name)
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
                if not _is_retryable(exc):
                    break
                # Continue to retry primary (idx==0) or backup model (idx==1).
                if idx + 1 >= len(attempts):
                    break
    else:
        last_error = "GEMINI_API_KEY is not configured on the server."

    cached_row = _get_exact_cached(db, role=role, request_hash=request_hash)
    if cached_row is not None:
        return AIProviderResult(
            data=dict(cached_row.response_json),
            cached=True,
            model_name=cached_row.model_name or primary_model,
        )

    raise AIUnavailableError(
        f"AI unavailable ({last_error}) and no cached result exists for this exact complaint and action log."
    )
