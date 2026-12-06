from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.invoices import _invoice_out
from app.api.schemas import FinanceRequest
from app.core.config import get_settings
from app.core.database import get_db_session
from app.engines.fingerprints import FingerprintInputError, fingerprint_stored_invoice
from app.ledger.factory import get_ledger_backend
from app.models.entities import Invoice, Offer
from app.services.audit import append_event

router = APIRouter(tags=["finance"])
DbSession = Annotated[Session, Depends(get_db_session)]
ledger = get_ledger_backend()


class RegistryState(BaseModel):
    matched: bool
    state: str | None


@router.get("/registry/check", response_model=RegistryState)
def registry_check(
    session: DbSession,
    commitment: Annotated[str, Query(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")],
) -> RegistryState:
    state = ledger.state(session, commitment)
    return RegistryState(matched=state is not None, state=state)


@router.get("/lenders/queue")
def lender_queue(session: DbSession) -> list[dict[str, object]]:
    invoices = session.scalars(
        select(Invoice)
        .where(Invoice.status.in_(("OFFERED", "FINANCED")))
        .order_by(Invoice.invoice_date.desc(), Invoice.id)
    ).all()
    return [_lender_invoice_out(session, invoice) for invoice in invoices]


def _lender_invoice_out(session: Session, invoice: Invoice) -> dict[str, object]:
    return _invoice_out(session, invoice, include_documents=True)


@router.post("/invoices/{invoice_id}/finance", status_code=200)
def finance_invoice(
    invoice_id: str, request: FinanceRequest, session: DbSession
) -> dict[str, object]:
    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    pepper = get_settings().fingerprint_pepper
    try:
        commitment, _, _ = fingerprint_stored_invoice(invoice, pepper or "")
    except FingerprintInputError as exc:
        raise HTTPException(
            status_code=409, detail=f"Invoice cannot be fingerprinted: {exc}"
        ) from exc

    if ledger.state(session, commitment) is not None:
        raise HTTPException(
            status_code=409,
            detail="This invoice commitment already has a lien; double financing is blocked.",
        )
    offer = session.scalar(select(Offer).where(Offer.invoice_id == invoice.id))
    if invoice.status != "OFFERED" or offer is None or offer.tier not in {"AUTO_OFFER", "REVIEW"}:
        raise HTTPException(
            status_code=409,
            detail="Financing requires a confirmed, eligible M4 offer.",
        )

    if not ledger.finance(session, commitment, request.lender_ref.strip()):
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="This invoice commitment already has a lien; double financing is blocked.",
        )
    invoice.status = "FINANCED"
    append_event(
        session,
        invoice.id,
        "finance.lien_claimed",
        {"status": "FINANCED", "lender_ref": request.lender_ref.strip()},
    )
    session.commit()
    return {
        "invoice_id": invoice.id,
        "status": invoice.status,
        "lien_state": "Financed",
        "lender_ref": request.lender_ref.strip(),
    }
