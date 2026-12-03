"""Invoice upload, listing, inspection, confirmation, offer, finance, settle, and dispute API."""

from fastapi import APIRouter, Body, Depends, File, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import AuthenticatedUser, require_roles
from app.schemas.auth import UserRole
from app.schemas.common import ErrorEnvelope
from app.schemas.invoice import InvoiceDetailOut, InvoiceListOut, OfferOut
from app.services.invoices import (
    dispute_invoice,
    finance_invoice,
    generate_or_get_offer,
    get_invoice_or_404,
    issue_confirmation_link,
    list_invoices,
    settle_invoice,
    submit_invoice,
    to_invoice_detail,
    to_invoice_summary,
    to_offer_out,
)

router = APIRouter(prefix="/invoices", tags=["invoices"])

_ANY_ROLE = (UserRole.SUPPLIER, UserRole.BUYER, UserRole.LENDER, UserRole.AUDITOR)


@router.post(
    "",
    response_model=InvoiceDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Upload invoice PDF and optional PO / delivery receipt PDFs",
    responses={
        401: {"model": ErrorEnvelope, "description": "Missing or invalid JWT"},
        403: {"model": ErrorEnvelope, "description": "Requires supplier role"},
        422: {"model": ErrorEnvelope, "description": "PDF extraction or validation failed"},
    },
)
async def upload_invoice(
    invoice: UploadFile = File(..., description="Tax invoice PDF"),
    po: UploadFile | None = File(default=None, description="Optional Purchase Order PDF"),
    delivery_receipt: UploadFile | None = File(
        default=None, description="Optional Delivery Receipt PDF"
    ),
    user: AuthenticatedUser = Depends(require_roles(UserRole.SUPPLIER)),
    db: Session = Depends(get_db),
) -> InvoiceDetailOut:
    """Encrypt documents off-chain, extract fields, verify, fingerprint, and check duplicates."""
    invoice_bytes = await invoice.read()
    if not invoice_bytes:
        raise AppError(
            code="EMPTY_FILE",
            message="Uploaded invoice PDF is empty",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    po_bytes = await po.read() if po is not None else None
    dr_bytes = await delivery_receipt.read() if delivery_receipt is not None else None

    inv = submit_invoice(
        db,
        user=user,
        invoice_bytes=invoice_bytes,
        invoice_filename=invoice.filename or "invoice.pdf",
        po_bytes=po_bytes if po_bytes else None,
        po_filename=po.filename if po else None,
        dr_bytes=dr_bytes if dr_bytes else None,
        dr_filename=delivery_receipt.filename if delivery_receipt else None,
    )
    return to_invoice_detail(db, inv)


@router.get(
    "",
    response_model=InvoiceListOut,
    summary="List invoices",
    responses={
        401: {"model": ErrorEnvelope, "description": "Unauthorized"},
    },
)
def get_invoices(
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> InvoiceListOut:
    """List submitted invoices ordered newest first."""
    rows = list_invoices(db)
    return InvoiceListOut(
        items=[to_invoice_summary(row) for row in rows],
        total=len(rows),
    )


@router.get(
    "/{invoice_id}",
    response_model=InvoiceDetailOut,
    summary="Get invoice details, verification results, timeline, and offer",
    responses={
        404: {"model": ErrorEnvelope, "description": "Invoice not found"},
    },
)
def get_invoice_detail(
    invoice_id: str,
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> InvoiceDetailOut:
    """Return invoice state, verification evidence, confirmation, offer, and simulated flags."""
    inv = get_invoice_or_404(db, invoice_id)
    return to_invoice_detail(db, inv)


@router.post(
    "/{invoice_id}/confirmation-link",
    summary="Generate signed buyer confirmation URL",
    responses={
        200: {
            "description": "Signed confirmation link created",
            "content": {
                "application/json": {
                    "example": {
                        "invoice_id": "inv-uuid",
                        "token": "signed-token",
                        "url": "/confirm/signed-token",
                    }
                }
            },
        },
        404: {"model": ErrorEnvelope, "description": "Invoice not found"},
        409: {"model": ErrorEnvelope, "description": "Illegal invoice status"},
    },
)
def create_invoice_confirmation_link(
    invoice_id: str,
    user: AuthenticatedUser = Depends(
        require_roles(UserRole.SUPPLIER, UserRole.BUYER, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Mint a time-limited signed confirmation link for the buyer."""
    token, url = issue_confirmation_link(db, invoice_id=invoice_id, actor=user)
    return {"invoice_id": invoice_id, "token": token, "url": url}


@router.get(
    "/{invoice_id}/offer",
    response_model=OfferOut,
    summary="Compute or fetch risk scorecard offer for a confirmed invoice",
    responses={
        404: {"model": ErrorEnvelope, "description": "Invoice not found"},
        409: {"model": ErrorEnvelope, "description": "Invoice must be CONFIRMED first"},
    },
)
def get_invoice_offer(
    invoice_id: str,
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> OfferOut:
    """Run deterministic risk scorecard + IsolationForest anomaly model and return Offer."""
    offer = generate_or_get_offer(db, invoice_id=invoice_id)
    return to_offer_out(offer)


@router.post(
    "/{invoice_id}/finance",
    response_model=InvoiceDetailOut,
    summary="Finance an offered invoice atomically (lender only)",
    responses={
        403: {"model": ErrorEnvelope, "description": "Requires lender role"},
        404: {"model": ErrorEnvelope, "description": "Invoice not found"},
        409: {
            "model": ErrorEnvelope,
            "description": "Already financed in lien registry or illegal transition",
        },
    },
)
def finance_invoice_route(
    invoice_id: str,
    user: AuthenticatedUser = Depends(require_roles(UserRole.LENDER)),
    db: Session = Depends(get_db),
) -> InvoiceDetailOut:
    """Register an atomic lien on the commitment; returns 409 ALREADY_FINANCED on collision."""
    inv = finance_invoice(db, invoice_id=invoice_id, lender=user)
    return to_invoice_detail(db, inv)


@router.post(
    "/{invoice_id}/settle",
    response_model=InvoiceDetailOut,
    summary="Settle a financed invoice",
    responses={
        403: {"model": ErrorEnvelope, "description": "Requires buyer or lender role"},
        409: {"model": ErrorEnvelope, "description": "Illegal status transition"},
    },
)
def settle_invoice_route(
    invoice_id: str,
    user: AuthenticatedUser = Depends(require_roles(UserRole.BUYER, UserRole.LENDER)),
    db: Session = Depends(get_db),
) -> InvoiceDetailOut:
    """Transition a financed invoice and its lien to SETTLED."""
    inv = settle_invoice(db, invoice_id=invoice_id, actor=user)
    return to_invoice_detail(db, inv)


@router.post(
    "/{invoice_id}/dispute",
    response_model=InvoiceDetailOut,
    summary="Dispute an invoice",
    responses={
        403: {"model": ErrorEnvelope, "description": "Requires buyer, lender, or auditor role"},
        409: {"model": ErrorEnvelope, "description": "Illegal status transition"},
    },
)
def dispute_invoice_route(
    invoice_id: str,
    payload: dict[str, str] | None = Body(
        default=None,
        examples=[{"reason": "Quantity discrepancy reported after delivery"}],
    ),
    user: AuthenticatedUser = Depends(
        require_roles(UserRole.BUYER, UserRole.LENDER, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
) -> InvoiceDetailOut:
    """Dispute a financed invoice (DISPUTED) or pre-financed invoice (REJECTED)."""
    reason = (payload or {}).get("reason", "Disputed via API")
    inv = dispute_invoice(db, invoice_id=invoice_id, actor=user, reason=reason)
    return to_invoice_detail(db, inv)
