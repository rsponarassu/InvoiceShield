"""Read-only AI Copilot assistance endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai.assistant import AssistRequest, AssistResponse, ask_assistant
from app.core.database import get_db
from app.core.security import AuthenticatedUser, require_roles
from app.schemas.auth import UserRole
from app.schemas.common import ErrorEnvelope

router = APIRouter(prefix="/ai", tags=["ai"])

_ANY_ROLE = (UserRole.SUPPLIER, UserRole.BUYER, UserRole.LENDER, UserRole.AUDITOR)


@router.post(
    "/assist",
    response_model=AssistResponse,
    summary="Ask the read-only AI Shield Copilot about invoices, risk, liens, or audit state",
    responses={401: {"model": ErrorEnvelope, "description": "Unauthorized"}},
)
def ai_assist_route(
    payload: AssistRequest,
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> AssistResponse:
    """Provide grounded advisory explanations without ever altering domain state."""
    return ask_assistant(db, payload)
