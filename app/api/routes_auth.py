"""Demo authentication endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import AuthenticatedUser, create_access_token, get_current_user
from app.models.user import Organization, User
from app.schemas.auth import DevLoginRequest, TokenResponse, UserOut
from app.schemas.common import ErrorEnvelope

router = APIRouter(prefix="/auth", tags=["auth"])

_SYNTHETIC_TAX_IDS = {
    "supplier": "27AAACS1234F1Z5",
    "buyer": "29AABCB5678G1Z2",
    "lender": "27AABCL9012H1Z8",
    "auditor": "27AAACA3456K1Z1",
}


def _sanitize_account_id(raw: str) -> str:
    cleaned = "".join(ch for ch in raw.strip().lower() if ch.isalnum() or ch in ("-", "_"))
    return cleaned or "default"


@router.post(
    "/dev-login",
    response_model=TokenResponse,
    summary="Demo-only role login issuing a signed JWT",
    responses={
        403: {"model": ErrorEnvelope, "description": "Disabled when DEMO_MODE=false"},
        422: {"model": ErrorEnvelope, "description": "Unsupported role"},
    },
)
def dev_login(
    payload: DevLoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Issue a JWT for a synthetic user of the requested role (demo mode only)."""
    settings = get_settings()
    if not settings.demo_mode:
        raise AppError(
            code="DEV_LOGIN_DISABLED",
            message="Demo login endpoint is disabled outside DEMO_MODE.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    account_id = _sanitize_account_id(payload.account_id)
    email = f"{payload.role.value}+{account_id}@invoiceshield.local"

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        org_name = f"Demo {payload.role.value.title()} Org ({account_id})"
        org = db.scalar(
            select(Organization).where(
                Organization.name == org_name,
                Organization.org_type == payload.role.value,
            )
        )
        if org is None:
            org = Organization(
                name=org_name,
                tax_id=_SYNTHETIC_TAX_IDS[payload.role.value],
                org_type=payload.role.value,
            )
            db.add(org)
            db.flush()

        user = User(
            email=email,
            name=f"Demo {payload.role.value.title()} ({account_id})",
            role=payload.role.value,
            account_id=account_id,
            organization_id=org.id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    token, expires_in = create_access_token(
        user_id=user.id,
        role=payload.role,
        organization_id=user.organization_id,
        account_id=user.account_id,
        email=user.email,
    )

    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserOut(
            id=user.id,
            email=user.email,
            name=user.name,
            role=payload.role,
            organization_id=user.organization_id,
            account_id=user.account_id,
        ),
    )


@router.get(
    "/me",
    response_model=UserOut,
    summary="Return the authenticated user's JWT claims",
    responses={
        401: {"model": ErrorEnvelope, "description": "Missing or invalid Bearer token"},
    },
)
def read_me(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    """Return profile details for the currently authenticated JWT subject."""
    user = db.scalar(select(User).where(User.id == current_user.user_id))
    name = user.name if user else f"{current_user.role.value} ({current_user.account_id})"
    return UserOut(
        id=current_user.user_id,
        email=current_user.email,
        name=name,
        role=current_user.role,
        organization_id=current_user.organization_id,
        account_id=current_user.account_id,
    )
