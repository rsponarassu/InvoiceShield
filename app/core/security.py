"""JWT authentication and role-based access control dependencies."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.auth import UserRole

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Claims extracted from a verified JWT access token."""

    user_id: str
    role: UserRole
    organization_id: str | None
    account_id: str
    email: str


def create_access_token(
    *,
    user_id: str,
    role: UserRole,
    organization_id: str | None,
    account_id: str,
    email: str,
) -> tuple[str, int]:
    """Mint a signed HS256 JWT token and return (token, expires_in_seconds)."""
    settings = get_settings()
    expires_seconds = settings.jwt_expire_minutes * 60
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "role": role.value,
        "org_id": organization_id,
        "account_id": account_id,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_seconds)).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_seconds


def decode_access_token(token: str) -> AuthenticatedUser:
    """Validate a JWT token and return the AuthenticatedUser."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
        return AuthenticatedUser(
            user_id=str(payload["sub"]),
            role=UserRole(payload["role"]),
            organization_id=payload.get("org_id"),
            account_id=str(payload.get("account_id", "default")),
            email=str(payload.get("email", "")),
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(
            code="TOKEN_EXPIRED",
            message="Authentication token has expired",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except (jwt.InvalidTokenError, KeyError, ValueError) as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid authentication token",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    """FastAPI dependency requiring a valid Bearer JWT."""
    if credentials is None or not credentials.credentials:
        raise AppError(
            code="UNAUTHORIZED",
            message="Missing Bearer authentication token",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return decode_access_token(credentials.credentials)


def require_roles(*allowed_roles: UserRole) -> Callable[..., AuthenticatedUser]:
    """Build a FastAPI dependency enforcing role-based access control."""
    allowed_set = set(allowed_roles)

    def _dependency(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if user.role not in allowed_set:
            raise AppError(
                code="FORBIDDEN",
                message=f"Role '{user.role.value}' is not permitted for this action",
                status_code=status.HTTP_403_FORBIDDEN,
                details={"required_roles": sorted(r.value for r in allowed_set)},
            )
        return user

    return _dependency
