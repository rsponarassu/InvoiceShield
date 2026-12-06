import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import literal_column, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db_session
from app.engines.extraction_schema import InvoiceExtraction
from app.engines.extractor import TextLayerExtractor
from app.engines.pdf_text import PDFProcessingError, PDFTextReader
from app.engines.verifier import VerificationEngine, read_pdf_metadata
from app.models.entities import (
    BuyerConfirmation,
    Document,
    FileFingerprint,
    Invoice,
    InvoiceLineItem,
    Offer,
    RiskAssessment,
    VerificationResult,
    new_id,
)
from app.services.audit import append_event
from app.services.deduplication import record_fingerprint_evidence
from app.services.encrypted_storage import LocalEncryptedStorage, StorageConfigurationError

router = APIRouter(tags=["invoices"])
DbSession = Annotated[Session, Depends(get_db_session)]


def _storage() -> LocalEncryptedStorage:
    settings = get_settings()
    try:
        return LocalEncryptedStorage(settings.storage_dir, settings.wrapping_key_base64)
    except StorageConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def _read_pdf(upload: UploadFile, label: str, maximum_bytes: int) -> bytes:
    filename = (upload.filename or "document.pdf").replace("\\", "/").rsplit("/", 1)[-1]
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail=f"{label} must be a PDF file.")
    contents = await upload.read(maximum_bytes + 1)
    if len(contents) > maximum_bytes:
        limit_mib = max(1, maximum_bytes // (1024 * 1024))
        raise HTTPException(
            status_code=413, detail=f"{label} exceeds the {limit_mib} MiB upload limit."
        )
    if len(contents) < 8 or not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail=f"{label} is not a readable PDF file.")
    return contents


def _document_out(document: Document) -> dict[str, object]:
    return {
        "id": document.id,
        "type": document.document_type,
        "filename": document.original_filename,
        "sha256": document.sha256,
        "size_bytes": document.byte_size,
        "encrypted": True,
    }


def _invoice_out(
    session: Session, invoice: Invoice, include_documents: bool = False
) -> dict[str, object]:
    result: dict[str, object] = {
        "id": invoice.id,
        "status": invoice.status,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
        "supplier_name": invoice.supplier_name,
        "supplier_tax_id": invoice.supplier_tax_id,
        "buyer_name": invoice.buyer_name,
        "buyer_tax_id": invoice.buyer_tax_id,
        "currency": invoice.currency,
        "amount": str(invoice.amount) if invoice.amount is not None else None,
        "extraction_confidence": invoice.extraction_confidence,
        "extraction_errors": invoice.extraction_errors,
        "extraction": invoice.extraction_data,
    }
    if include_documents:
        documents = session.scalars(
            select(Document)
            .where(Document.invoice_id == invoice.id)
            .order_by(Document.document_type)
        ).all()
        line_items = session.scalars(
            select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == invoice.id)
        ).all()
        result["documents"] = [_document_out(document) for document in documents]
        result["line_items"] = [
            {
                "description": item.description,
                "quantity": str(item.quantity),
                "unit_price": str(item.unit_price),
                "line_total": str(item.line_total),
            }
            for item in line_items
        ]
        verification_results = session.scalars(
            select(VerificationResult)
            .where(VerificationResult.invoice_id == invoice.id)
            .order_by(VerificationResult.check_name)
        ).all()
        result["verification_results"] = [
            {
                "check_name": item.check_name,
                "outcome": item.outcome,
                "weight": item.weight,
                "evidence": json.loads(item.evidence),
            }
            for item in verification_results
        ]
        file_fingerprint = session.scalar(
            select(FileFingerprint).where(FileFingerprint.invoice_id == invoice.id)
        )
        result["deduplication"] = (
            {
                "file_sha256": file_fingerprint.sha256,
                "perceptual_hash": file_fingerprint.perceptual_hash,
                "exact_duplicate": file_fingerprint.exact_duplicate_invoice_id is not None,
                "possible_duplicate": file_fingerprint.near_duplicate_invoice_id is not None,
                "similarity": (
                    float(file_fingerprint.similarity)
                    if file_fingerprint.similarity is not None
                    else None
                ),
            }
            if file_fingerprint is not None
            else None
        )
        confirmation = session.scalar(
            select(BuyerConfirmation).where(BuyerConfirmation.invoice_id == invoice.id)
        )
        result["buyer_confirmation"] = (
            {
                "state": confirmation.state,
                "confirmed_at": confirmation.confirmed_at.isoformat()
                if confirmation.confirmed_at
                else None,
            }
            if confirmation is not None
            else None
        )
        assessment = session.scalar(
            select(RiskAssessment).where(RiskAssessment.invoice_id == invoice.id)
        )
        result["risk_assessment"] = (
            {
                "profile_version": assessment.profile_version,
                "trust_score": assessment.trust_score,
                "tier": assessment.tier,
                "score_status": assessment.score_status,
                "coverage": float(assessment.coverage),
                "confidence_score": assessment.confidence_score,
                "confidence_label": assessment.confidence_label,
                "dimensions": json.loads(assessment.dimensions),
                "reason_codes": json.loads(assessment.reason_codes),
                "probability_of_default": str(assessment.probability_of_default)
                if assessment.probability_of_default is not None
                else None,
                "loss_given_default": str(assessment.loss_given_default)
                if assessment.loss_given_default is not None
                else None,
                "expected_loss": str(assessment.expected_loss)
                if assessment.expected_loss is not None
                else None,
                "source_label": assessment.source_label,
            }
            if assessment is not None
            else None
        )
        offer = session.scalar(select(Offer).where(Offer.invoice_id == invoice.id))
        result["offer"] = (
            {
                "trust_score": offer.trust_score,
                "tier": offer.tier,
                "advance_rate": str(offer.advance_rate),
                "advance_amount": str(
                    (
                        (invoice.amount or Decimal("0")) * offer.advance_rate / Decimal("100")
                    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                ),
                "fee": str(offer.fee),
                "reason_codes": json.loads(offer.reason_codes),
                "source_label": "Simulated terms",
            }
            if offer is not None
            else None
        )
    return result


@router.post("/invoices", status_code=201)
async def create_invoice(
    session: DbSession,
    invoice: Annotated[UploadFile, File()],
    purchase_order: Annotated[UploadFile | None, File()] = None,
    delivery_receipt: Annotated[UploadFile | None, File()] = None,
) -> dict[str, object]:
    settings = get_settings()
    maximum_bytes = settings.max_upload_bytes
    uploads: list[tuple[str, UploadFile, bytes]] = [
        ("invoice", invoice, await _read_pdf(invoice, "Invoice", maximum_bytes))
    ]
    try:
        pdf_text = PDFTextReader().extract(uploads[0][2])
    except PDFProcessingError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    if purchase_order is not None:
        uploads.append(
            (
                "purchase_order",
                purchase_order,
                await _read_pdf(purchase_order, "Purchase order", maximum_bytes),
            )
        )
    if delivery_receipt is not None:
        uploads.append(
            (
                "delivery_receipt",
                delivery_receipt,
                await _read_pdf(delivery_receipt, "Delivery receipt", maximum_bytes),
            )
        )

    storage = _storage()
    invoice_id = new_id()
    stored_paths: list[str] = []
    try:
        documents: list[Document] = []
        for document_type, upload, contents in uploads:
            document_id = new_id()
            encrypted = storage.encrypt_and_store(document_id, contents)
            stored_paths.append(encrypted.relative_path)
            filename = (
                (upload.filename or f"{document_type}.pdf")
                .replace("\\", "/")
                .rsplit("/", 1)[-1][:255]
            )
            documents.append(
                Document(
                    id=document_id,
                    invoice_id=invoice_id,
                    document_type=document_type,
                    original_filename=filename,
                    content_type="application/pdf",
                    byte_size=encrypted.byte_size,
                    encrypted_path=encrypted.relative_path,
                    sha256=encrypted.sha256,
                    wrapped_key=encrypted.wrapped_key,
                    wrap_nonce=encrypted.wrap_nonce,
                )
            )

        invoice_document = documents[0]
        decrypted_invoice = storage.decrypt(
            invoice_document.id,
            invoice_document.encrypted_path,
            invoice_document.wrapped_key,
            invoice_document.wrap_nonce,
        )
        extraction: InvoiceExtraction = TextLayerExtractor().extract(
            decrypted_invoice, text_override=pdf_text.text
        )
        extraction = extraction.model_copy(
            update={
                "extractor": (
                    "ocr" if any(page.method == "ocr" for page in pdf_text.pages) else "text-layer"
                )
            }
        )
        extraction.missing_fields.extend(
            f"page_{page.page_number}_ocr_unavailable"
            for page in pdf_text.pages
            if page.method == "unavailable"
        )
        documents_by_type = {document.document_type: document for document in documents}
        supporting_extractions: dict[str, InvoiceExtraction | None] = {
            "purchase_order": None,
            "delivery_receipt": None,
        }
        for document_type in supporting_extractions:
            supporting_document = documents_by_type.get(document_type)
            if supporting_document is not None:
                supporting_bytes = storage.decrypt(
                    supporting_document.id,
                    supporting_document.encrypted_path,
                    supporting_document.wrapped_key,
                    supporting_document.wrap_nonce,
                )
                supporting_extractions[document_type] = TextLayerExtractor().extract(
                    supporting_bytes
                )
        checks = VerificationEngine().verify(
            extraction,
            supporting_extractions["purchase_order"],
            supporting_extractions["delivery_receipt"],
            read_pdf_metadata(decrypted_invoice),
            settings.match_tolerance,
        )
        failed = any(check.outcome == "fail" for check in checks)
        all_passed = all(check.outcome == "pass" for check in checks)
        record = Invoice(
            id=invoice_id,
            status="FLAGGED" if failed else "VERIFIED" if all_passed else "SUBMITTED",
            supplier_name=extraction.supplier_name,
            supplier_tax_id=extraction.supplier_tax_id,
            buyer_name=extraction.buyer_name,
            buyer_tax_id=extraction.buyer_tax_id,
            invoice_number=extraction.invoice_number,
            invoice_date=extraction.invoice_date,
            currency=extraction.currency,
            amount=extraction.total_amount,
            extraction_confidence=extraction.confidence,
            extraction_data=extraction.model_dump(mode="json"),
            extraction_errors=[
                f"Missing or unreadable field: {field}" for field in extraction.missing_fields
            ],
        )
        record_fingerprint_evidence(
            session,
            invoice_id,
            extraction,
            decrypted_invoice,
            invoice_document.sha256,
            settings.fingerprint_pepper or "",
        )
        session.add(record)
        append_event(session, invoice_id, "invoice.created", {"status": record.status})
        if record.status != "SUBMITTED":
            append_event(
                session, invoice_id, "invoice.status_changed", {"from": None, "to": record.status}
            )
        session.add_all(documents)
        session.add_all(
            InvoiceLineItem(
                invoice_id=invoice_id,
                description=item.description,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.line_total,
            )
            for item in extraction.line_items
        )
        session.add_all(
            VerificationResult(
                invoice_id=invoice_id,
                check_name=check.check_name,
                outcome=check.outcome,
                weight=check.weight,
                evidence=json.dumps(check.evidence, separators=(",", ":"), sort_keys=True),
            )
            for check in checks
        )
        session.commit()
        session.refresh(record)
        return _invoice_out(session, record, include_documents=True)
    except Exception:
        session.rollback()
        for relative_path in stored_paths:
            storage.remove(relative_path)
        raise


@router.get("/invoices")
def list_invoices(session: DbSession) -> list[dict[str, object]]:
    bind = session.get_bind()
    order_col = (
        literal_column("rowid").desc()
        if bind is not None and bind.dialect.name == "sqlite"
        else Invoice.id.desc()
    )
    invoices = session.scalars(select(Invoice).order_by(order_col)).all()
    return [_invoice_out(session, invoice) for invoice in invoices]


@router.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: str, session: DbSession) -> dict[str, object]:
    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return _invoice_out(session, invoice, include_documents=True)
