from __future__ import annotations

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.api.confirmations import ConfirmationDecision, issue_link, submit_confirmation
from app.api.finance import ledger as selected_ledger
from app.api.invoices import create_invoice
from app.core.config import get_settings
from app.core.database import get_db_session
from app.ledger.local import LocalLedgerBackend
from app.models.entities import (
    AuditEvent,
    BuyerConfirmation,
    ConfirmationLink,
    DemoSeed,
    Document,
    FileFingerprint,
    Fingerprint,
    Invoice,
    InvoiceLineItem,
    Lien,
    Offer,
    RiskAssessment,
    VerificationResult,
)
from app.services.encrypted_storage import LocalEncryptedStorage, StorageConfigurationError
from app.services.synthetic_samples import DOCUMENTS, generate_pdf

router = APIRouter(prefix="/demo", tags=["demo"])
DbSession = Annotated[Session, Depends(get_db_session)]
_SEED_KEY = "synthetic-primary"
_seed_lock = Lock()


def _ensure_demo_environment() -> None:
    if get_settings().environment.strip().lower() not in {"development", "test"}:
        raise HTTPException(
            status_code=403,
            detail=(
                "Demo seed/reset endpoints are disabled outside development and test environments."
            ),
        )


def _sample_pdf(kind: str) -> bytes:
    lines = list(DOCUMENTS[kind])
    if kind == "invoice":
        lines = [
            "Invoice Number: INV-SYN-M8-001" if line.startswith("Invoice Number:") else line
            for line in lines
        ]
    with TemporaryDirectory(prefix="invoiceshield-demo-seed-") as temporary:
        path = Path(temporary) / f"{kind}.pdf"
        generate_pdf(path, lines)
        return path.read_bytes()


def _upload(data: bytes, filename: str) -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(data))


def _finish_offer(session: Session, invoice: Invoice) -> None:
    if invoice.status == "VERIFIED":
        link = issue_link(invoice.id, session)
        token = str(link["confirmation_path"]).rsplit("/", 1)[-1]
        submit_confirmation(token, ConfirmationDecision(decision="accept"), session)
        session.refresh(invoice)
    if invoice.status not in {"OFFERED", "FINANCED"}:
        raise HTTPException(
            status_code=409,
            detail=(
                f"The synthetic seed did not reach an offer-ready state (status: {invoice.status})."
            ),
        )


def _seed_response(invoice: Invoice, created: bool) -> dict[str, object]:
    return {
        "created": created,
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "status": invoice.status,
        "label": "SYNTHETIC DEMO DATA — NOT A REAL TRANSACTION",
        "message": "Synthetic invoice is ready in the lender queue."
        if invoice.status == "OFFERED"
        else "Existing synthetic seed record returned.",
    }


@router.post("/seed")
async def seed_demo(session: DbSession) -> dict[str, object]:
    _ensure_demo_environment()
    with _seed_lock:
        seed = session.get(DemoSeed, _SEED_KEY)
        if seed is not None:
            invoice = session.get(Invoice, seed.invoice_id)
            if invoice is not None:
                _finish_offer(session, invoice)
                return _seed_response(invoice, created=False)
            session.delete(seed)
            session.commit()

        created = await create_invoice(
            session,
            invoice=_upload(_sample_pdf("invoice"), "invoice_synthetic_m8.pdf"),
            purchase_order=_upload(_sample_pdf("purchase_order"), "purchase_order_synthetic.pdf"),
            delivery_receipt=_upload(
                _sample_pdf("delivery_receipt"), "delivery_receipt_synthetic.pdf"
            ),
        )
        invoice = session.get(Invoice, str(created["id"]))
        if invoice is None:
            raise HTTPException(status_code=500, detail="Synthetic seed invoice was not persisted.")
        session.add(
            DemoSeed(seed_key=_SEED_KEY, invoice_id=invoice.id, created_at=datetime.now(UTC))
        )
        session.commit()
        _finish_offer(session, invoice)
        return _seed_response(invoice, created=True)


@router.post("/reset")
def reset_demo(session: DbSession) -> dict[str, object]:
    _ensure_demo_environment()
    if not isinstance(selected_ledger, LocalLedgerBackend):
        raise HTTPException(
            status_code=409,
            detail=(
                "Demo reset requires the local SQLite ledger; "
                "on-chain state cannot be reset safely."
            ),
        )

    seeds = session.scalars(select(DemoSeed)).all()
    invoice_ids = [seed.invoice_id for seed in seeds]
    if not invoice_ids:
        return {
            "reset": True,
            "deleted_seed_invoices": 0,
            "removed_encrypted_documents": 0,
            "preserved_audit_events": 0,
            "message": "No registered synthetic seed records to reset.",
        }

    documents = session.scalars(select(Document).where(Document.invoice_id.in_(invoice_ids))).all()
    commitments = session.scalars(
        select(Fingerprint.commitment).where(Fingerprint.invoice_id.in_(invoice_ids))
    ).all()
    audit_count = session.scalar(
        select(func.count(AuditEvent.id)).where(AuditEvent.invoice_id.in_(invoice_ids))
    )
    try:
        settings = get_settings()
        storage = LocalEncryptedStorage(settings.storage_dir, settings.wrapping_key_base64)
    except StorageConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Keep cross-invoice duplicate records valid when a seeded invoice was their candidate.
    session.execute(
        update(FileFingerprint)
        .where(
            FileFingerprint.invoice_id.not_in(invoice_ids),
            FileFingerprint.exact_duplicate_invoice_id.in_(invoice_ids),
        )
        .values(exact_duplicate_invoice_id=None)
    )
    session.execute(
        update(FileFingerprint)
        .where(
            FileFingerprint.invoice_id.not_in(invoice_ids),
            FileFingerprint.near_duplicate_invoice_id.in_(invoice_ids),
        )
        .values(near_duplicate_invoice_id=None, similarity=None)
    )
    # Retain hash-chained history but unlink it from the seed invoice being removed.
    session.execute(
        update(AuditEvent).where(AuditEvent.invoice_id.in_(invoice_ids)).values(invoice_id=None)
    )

    for model in (
        InvoiceLineItem,
        VerificationResult,
        BuyerConfirmation,
        ConfirmationLink,
        Offer,
        RiskAssessment,
        FileFingerprint,
        Fingerprint,
        Document,
    ):
        session.execute(delete(model).where(model.invoice_id.in_(invoice_ids)))
    session.execute(delete(Lien).where(Lien.commitment.in_(commitments)))
    session.execute(delete(DemoSeed).where(DemoSeed.seed_key == _SEED_KEY))
    session.execute(delete(Invoice).where(Invoice.id.in_(invoice_ids)))
    session.commit()

    for document in documents:
        storage.remove(document.encrypted_path)

    return {
        "reset": True,
        "deleted_seed_invoices": len(invoice_ids),
        "removed_encrypted_documents": len(documents),
        "preserved_audit_events": audit_count,
        "message": (
            "Registered synthetic demo seed records were removed; "
            "unrelated invoices were preserved."
        ),
    }
