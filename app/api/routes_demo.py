"""Demo-only reset and seed endpoints."""

import base64
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.schemas.common import ErrorEnvelope
from app.services.seed import reset_demo_state, seed_database
from samples.generate import SampleDocumentSpec, generate_variant

router = APIRouter(prefix="/demo", tags=["demo"])


def _require_demo_mode() -> None:
    if not get_settings().demo_mode:
        raise AppError(
            code="DEMO_MODE_DISABLED",
            message="Demo endpoints are disabled when DEMO_MODE=false",
            status_code=status.HTTP_403_FORBIDDEN,
        )


@router.post(
    "/reset",
    summary="Reset demo database tables and off-chain storage (DEMO_MODE only)",
    responses={403: {"model": ErrorEnvelope, "description": "Disabled outside DEMO_MODE"}},
)
def demo_reset(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Clear all demo state for a clean walkthrough."""
    _require_demo_mode()
    return reset_demo_state(db)


@router.post(
    "/seed",
    summary="Seed synthetic orgs, users, buyer histories, and anomaly model (DEMO_MODE only)",
    responses={403: {"model": ErrorEnvelope, "description": "Disabled outside DEMO_MODE"}},
)
def demo_seed(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Seed synthetic baseline entities and train the IsolationForest model."""
    _require_demo_mode()
    return seed_database(db)


@router.get(
    "/sample-triplet",
    summary="Generate base64-encoded synthetic PDF triplet for UI/demo upload (DEMO_MODE only)",
    responses={403: {"model": ErrorEnvelope, "description": "Disabled outside DEMO_MODE"}},
)
def demo_sample_triplet(
    variant: str = Query(
        default="clean",
        description=(
            "clean | near_duplicate | inflated_amount | missing_delivery_receipt | "
            "forged_po_supplier | edited_pdf_metadata"
        ),
    ),
    invoice_number: str = Query(default="INV-2026-0001"),
) -> dict[str, Any]:
    """Generate synthetic PDFs on the fly so UI users can test real multipart uploads in 1 click."""
    _require_demo_mode()
    try:
        triplet = generate_variant(
            variant,
            SampleDocumentSpec(invoice_number=invoice_number),
        )
    except ValueError as exc:
        raise AppError(
            code="INVALID_VARIANT",
            message=str(exc),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc

    return {
        "variant": variant,
        "invoice_number": invoice_number,
        "invoice_b64": base64.b64encode(triplet.invoice_pdf).decode("ascii"),
        "po_b64": base64.b64encode(triplet.po_pdf).decode("ascii") if triplet.po_pdf else None,
        "delivery_receipt_b64": (
            base64.b64encode(triplet.delivery_receipt_pdf).decode("ascii")
            if triplet.delivery_receipt_pdf
            else None
        ),
    }
