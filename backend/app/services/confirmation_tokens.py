from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True)
class SignedConfirmation:
    invoice_id: str
    nonce: str
    expires_at: datetime


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def nonce_digest(nonce: str) -> str:
    return hashlib.sha256(nonce.encode("utf-8")).hexdigest()


def issue_confirmation_token(
    invoice_id: str,
    secret: str,
    now: datetime | None = None,
    lifetime: timedelta = timedelta(days=7),
) -> tuple[str, str, datetime]:
    if len(secret.encode("utf-8")) < 32:
        raise ValueError("Confirmation signing secret must be at least 32 bytes.")
    issued = now or datetime.now(UTC)
    expires_at = issued + lifetime
    nonce = secrets.token_urlsafe(32)
    payload = json.dumps(
        {"v": 1, "invoice_id": invoice_id, "exp": int(expires_at.timestamp()), "nonce": nonce},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    encoded = _b64encode(payload)
    signature = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64encode(signature)}", nonce_digest(nonce), expires_at


def verify_confirmation_token(
    token: str, secret: str, now: datetime | None = None
) -> SignedConfirmation | None:
    if len(secret.encode("utf-8")) < 32 or len(token) > 2048:
        return None
    try:
        encoded, supplied_signature = token.split(".", maxsplit=1)
        expected_signature = hmac.new(
            secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(_b64decode(supplied_signature), expected_signature):
            return None
        payload = json.loads(_b64decode(encoded))
        invoice_id, nonce, expiry = payload["invoice_id"], payload["nonce"], payload["exp"]
        if payload.get("v") != 1 or not isinstance(invoice_id, str) or not isinstance(nonce, str):
            return None
        if not invoice_id or not nonce or not isinstance(expiry, int):
            return None
        expires_at = datetime.fromtimestamp(expiry, tz=UTC)
        if expires_at <= (now or datetime.now(UTC)):
            return None
        return SignedConfirmation(invoice_id, nonce, expires_at)
    except (ValueError, TypeError, KeyError, UnicodeDecodeError, json.JSONDecodeError):
        return None
