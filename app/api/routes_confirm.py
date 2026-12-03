"""Buyer confirmation endpoints via signed link (HTML page + JSON/form POST)."""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.schemas.common import ErrorEnvelope
from app.services.invoices import get_confirmation_context, submit_buyer_confirmation

router = APIRouter(tags=["confirmation"])
_TEMPLATES = Jinja2Templates(
    directory=str(Path(__file__).resolve().parent.parent / "templates")
)


@router.get(
    "/confirm/{token}",
    response_class=HTMLResponse,
    summary="Render buyer confirmation HTML page for signed token",
    responses={
        400: {"model": ErrorEnvelope, "description": "Invalid or expired confirmation token"},
    },
)
def render_confirmation_page(
    request: Request,
    token: str,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render minimal Jinja2 HTML page allowing buyer to accept or dispute an invoice."""
    inv, conf = get_confirmation_context(db, token=token)
    return _TEMPLATES.TemplateResponse(
        request,
        "confirm.html",
        {
            "token": token,
            "invoice_number": inv.invoice_number,
            "supplier_name": inv.supplier_name,
            "supplier_tax_id": inv.supplier_tax_id,
            "buyer_name": inv.buyer_name,
            "buyer_tax_id": inv.buyer_tax_id,
            "currency": inv.currency,
            "total": inv.total_minor / 100.0,
            "due_date": inv.due_date,
            "status": inv.status,
            "decision": conf.decision,
            "comment": conf.comment,
        },
    )


@router.post(
    "/confirm/{token}",
    summary="Accept or dispute an invoice via signed confirmation link (JSON or form)",
    responses={
        200: {
            "description": "Buyer confirmation recorded",
            "content": {
                "application/json": {
                    "example": {
                        "invoice_id": "inv-uuid",
                        "invoice_status": "CONFIRMED",
                        "decision": "accepted",
                        "comment": "Goods received in order",
                    }
                }
            },
        },
        400: {"model": ErrorEnvelope, "description": "Invalid or expired token"},
        409: {"model": ErrorEnvelope, "description": "Confirmation already recorded"},
    },
)
async def submit_confirmation_route(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Accept JSON `{decision, comment}` or HTML form data to record buyer decision."""
    content_type = request.headers.get("content-type", "").lower()
    decision = ""
    comment: str | None = None

    if "application/json" in content_type:
        body: Any = await request.json()
        if not isinstance(body, dict):
            raise AppError(
                code="VALIDATION_ERROR",
                message="JSON body must be an object",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        decision = str(body.get("decision", "")).strip().lower()
        comment = body.get("comment")
    else:
        form = await request.form()
        decision = str(form.get("decision", "")).strip().lower()
        raw_comment = form.get("comment")
        comment = str(raw_comment) if raw_comment else None

    inv, conf = submit_buyer_confirmation(
        db,
        token=token,
        decision=decision,
        comment=comment,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "invoice_id": inv.id,
            "invoice_status": inv.status,
            "decision": conf.decision,
            "comment": conf.comment,
        },
    )
