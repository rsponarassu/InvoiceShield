"""Privacy-preserving lien registry query endpoint."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthenticatedUser, require_roles
from app.ledger.factory import get_ledger_backend
from app.schemas.auth import UserRole
from app.schemas.common import ErrorEnvelope

router = APIRouter(prefix="/registry", tags=["registry"])


@router.get(
    "/check",
    summary="Check privacy-preserving lien state by commitment hash",
    responses={
        200: {
            "description": "Match/no-match state without revealing invoice content or lender_ref",
            "content": {
                "application/json": {
                    "example": {
                        "commitment": "a" * 64,
                        "state": "FINANCED",
                        "exists": True,
                    }
                }
            },
        },
        401: {"model": ErrorEnvelope, "description": "Unauthorized"},
    },
)
def check_registry_commitment(
    commitment: str = Query(..., min_length=16, max_length=128),
    _user: AuthenticatedUser = Depends(
        require_roles(UserRole.LENDER, UserRole.AUDITOR, UserRole.SUPPLIER, UserRole.BUYER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, str | bool]:
    """Return only state and existence for a commitment; never returns invoice or lender details."""
    ledger = get_ledger_backend(db)
    res = ledger.check_lien(commitment)
    return {
        "commitment": res.commitment,
        "state": res.state.value,
        "exists": res.exists,
    }
