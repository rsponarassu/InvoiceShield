"""Authentication and role schemas."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class UserRole(StrEnum):
    """Supported platform roles."""

    SUPPLIER = "supplier"
    BUYER = "buyer"
    LENDER = "lender"
    AUDITOR = "auditor"


class DevLoginRequest(BaseModel):
    """Demo-only login payload by role and optional account label."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "role": "supplier",
                "account_id": "default",
            }
        }
    )

    role: UserRole
    account_id: str = Field(
        default="default",
        min_length=1,
        max_length=64,
        description=(
            "Optional label to distinguish multiple accounts of the same role "
            "(e.g. lender-a, lender-b)."
        ),
    )


class UserOut(BaseModel):
    """Public user summary returned alongside auth tokens."""

    id: str
    email: str
    name: str
    role: UserRole
    organization_id: str | None = None
    account_id: str


class TokenResponse(BaseModel):
    """JWT access token response."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "expires_in": 7200,
                "user": {
                    "id": "11111111-1111-1111-1111-111111111111",
                    "email": "supplier+default@invoiceshield.local",
                    "name": "Demo Supplier (default)",
                    "role": "supplier",
                    "organization_id": "22222222-2222-2222-2222-222222222222",
                    "account_id": "default",
                },
            }
        }
    )

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
