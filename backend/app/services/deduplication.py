from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.extraction_schema import InvoiceExtraction
from app.engines.fingerprints import (
    NEAR_DUPLICATE_THRESHOLD,
    FingerprintInputError,
    amounts_within_near_duplicate_tolerance,
    fingerprint_invoice,
    fingerprint_stored_invoice,
    line_item_shingles,
    minhash_similarity,
    party_identifier,
    pdf_difference_hash,
)
from app.models.entities import (
    Document,
    FileFingerprint,
    Fingerprint,
    Invoice,
    InvoiceLineItem,
)


def _line_items(session: Session, invoice_id: str) -> list[InvoiceLineItem]:
    return list(
        session.scalars(
            select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == invoice_id)
        ).all()
    )


def record_fingerprint_evidence(
    session: Session,
    invoice_id: str,
    extraction: InvoiceExtraction,
    pdf_bytes: bytes,
    file_sha256: str,
    pepper: str,
) -> FileFingerprint:
    commitment: str | None = None
    supplier_id = party_identifier(extraction.supplier_tax_id, extraction.supplier_name)
    buyer_id = party_identifier(extraction.buyer_tax_id, extraction.buyer_name)
    try:
        commitment, supplier_id, buyer_id = fingerprint_invoice(extraction, pepper)
    except FingerprintInputError:
        pass

    existing_invoices = list(session.scalars(select(Invoice)).all())
    exact_duplicate_id: str | None = None
    near_duplicate_id: str | None = None
    near_similarity: float | None = None
    current_lines = line_item_shingles(extraction.line_items)

    # The existing per-commitment row is the canonical first-seen pointer. Scanning
    # invoices also recognizes M1 records created before fingerprint persistence.
    if commitment:
        first_seen = session.scalar(
            select(Fingerprint).where(Fingerprint.commitment == commitment)
        )
        if first_seen is not None:
            exact_duplicate_id = first_seen.invoice_id

    if exact_duplicate_id is None:
        old_invoice_document = session.scalar(
            select(Document)
            .where(Document.document_type == "invoice", Document.sha256 == file_sha256)
            .limit(1)
        )
        if old_invoice_document is not None:
            exact_duplicate_id = old_invoice_document.invoice_id

    if exact_duplicate_id is None:
        for prior in existing_invoices:
            prior_commitment: str | None = None
            prior_supplier = party_identifier(prior.supplier_tax_id, prior.supplier_name)
            prior_buyer = party_identifier(prior.buyer_tax_id, prior.buyer_name)
            try:
                prior_commitment, prior_supplier, prior_buyer = fingerprint_stored_invoice(
                    prior, pepper
                )
            except FingerprintInputError:
                pass
            if commitment and prior_commitment == commitment:
                exact_duplicate_id = prior.id
                break
            if (
                not supplier_id
                or not buyer_id
                or supplier_id != prior_supplier
                or buyer_id != prior_buyer
                or extraction.total_amount is None
                or prior.amount is None
                or not amounts_within_near_duplicate_tolerance(
                    Decimal(extraction.total_amount), Decimal(prior.amount)
                )
            ):
                continue
            prior_lines = _line_items(session, prior.id)
            similarity = minhash_similarity(current_lines, line_item_shingles(prior_lines))
            if similarity >= NEAR_DUPLICATE_THRESHOLD and (
                near_similarity is None or similarity > near_similarity
            ):
                near_duplicate_id = prior.id
                near_similarity = similarity

    if commitment:
        first_seen = session.scalar(
            select(Fingerprint).where(Fingerprint.commitment == commitment)
        )
        if first_seen is None:
            session.add(Fingerprint(invoice_id=invoice_id, commitment=commitment))

    evidence = FileFingerprint(
        invoice_id=invoice_id,
        sha256=file_sha256,
        perceptual_hash=pdf_difference_hash(pdf_bytes),
        exact_duplicate_invoice_id=exact_duplicate_id,
        near_duplicate_invoice_id=near_duplicate_id,
        similarity=Decimal(str(near_similarity)) if near_similarity is not None else None,
    )
    session.add(evidence)
    return evidence
