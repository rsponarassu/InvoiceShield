"""Buyer confirmation signed link generation and verification."""

from __future__ import annotations

from typing import Any

from fastapi import status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import Settings, get_settings
from app.core.errors import AppError


def create_confirmation_token(
    *,
    invoice_id: str,
    token_id: str,
    settings: Settings | None = None,
) -> str:
    """Mint a time-limited signed confirmation token for a buyer."""
    cfg = settings or get_settings()
    serializer = URLSafeTimedSerializer(cfg.confirmation_secret, salt="buyer-confirmation")
    return serializer.dumps({"invoice_id": invoice_id, "token_id": token_id})


def verify_confirmation_token(
    token: str,
    *,
    max_age_seconds: int = 86400 * 7,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Validate signed buyer confirmation token and return embedded claims."""
    cfg = settings or get_settings()
    serializer = URLSafeTimedSerializer(cfg.confirmation_secret, salt="buyer-confirmation")
    try:
        payload = serializer.loads(token, max_age=max_age_seconds)
    except SignatureExpired as exc:
        raise AppError(
            code="CONFIRMATION_TOKEN_EXPIRED",
            message="Buyer confirmation link has expired",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    except BadSignature as exc:
        raise AppError(
            code="INVALID_CONFIRMATION_TOKEN",
            message="Invalid buyer confirmation link",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    if not isinstance(payload, dict) or "invoice_id" not in payload or "token_id" not in payload:
        raise AppError(
            code="INVALID_CONFIRMATION_TOKEN",
            message="Malformed confirmation token payload",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return payload
