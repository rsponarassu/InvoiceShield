"""Encrypted off-chain document storage, metadata parsing, and disclosure tokens."""

from __future__ import annotations

import io
from typing import Any
from uuid import uuid4

from fastapi import status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.crypto import (
    compute_pdf_dhash,
    compute_sha256,
    decrypt_envelope,
    encrypt_envelope,
)
from app.core.errors import AppError
from app.models.invoice import Document
from app.services.object_store import get_object_store


def extract_pdf_metadata(pdf_bytes: bytes) -> dict[str, Any]:
    """Extract PDF metadata dictionary safely via pypdf."""
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        raw = reader.metadata or {}
        return {str(k): str(v) for k, v in raw.items() if v is not None}
    except Exception as exc:
        return {"_error": str(exc)}


def store_encrypted_document(
    db: Session,
    *,
    invoice_id: str | None,
    doc_type: str,
    filename: str,
    content_type: str,
    raw_bytes: bytes,
    uploaded_by_user_id: str | None,
    settings: Settings | None = None,
) -> Document:
    """Encrypt bytes with AES-256-GCM envelope encryption and persist metadata."""
    cfg = settings or get_settings()
    cfg.storage_dir.mkdir(parents=True, exist_ok=True)

    doc_id = str(uuid4())
    blob = encrypt_envelope(raw_bytes, cfg.master_key)
    store = get_object_store(cfg)
    enc_location = store.put_bytes(f"{doc_id}.enc", blob.ciphertext)

    sha256 = compute_sha256(raw_bytes)
    dhash = compute_pdf_dhash(raw_bytes)
    metadata = extract_pdf_metadata(raw_bytes)

    doc = Document(
        id=doc_id,
        invoice_id=invoice_id,
        doc_type=doc_type,
        filename=filename or f"{doc_type}.pdf",
        content_type=content_type or "application/pdf",
        encrypted_path=enc_location,
        wrapped_dek=blob.wrapped_dek,
        nonce=blob.nonce,
        key_nonce=blob.key_nonce,
        sha256=sha256,
        perceptual_hash=dhash,
        pdf_metadata=metadata,
        uploaded_by_user_id=uploaded_by_user_id,
    )
    db.add(doc)
    db.flush()
    return doc


def load_decrypted_document(doc: Document, settings: Settings | None = None) -> bytes:
    """Read ciphertext from off-chain object store and decrypt via envelope key."""
    cfg = settings or get_settings()
    store = get_object_store(cfg)
    try:
        ciphertext = store.get_bytes(doc.encrypted_path)
    except FileNotFoundError as exc:
        raise AppError(
            code="DOCUMENT_BLOB_MISSING",
            message="Encrypted document payload is missing from off-chain storage",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc
    return decrypt_envelope(
        ciphertext=ciphertext,
        wrapped_dek_b64=doc.wrapped_dek,
        nonce_b64=doc.nonce,
        key_nonce_b64=doc.key_nonce,
        master_key_b64=cfg.master_key,
    )


def create_disclosure_token(
    *,
    document_id: str,
    auditor_id: str,
    settings: Settings | None = None,
) -> str:
    """Create a time-limited signed disclosure token scoped to one document."""
    cfg = settings or get_settings()
    serializer = URLSafeTimedSerializer(cfg.confirmation_secret, salt="auditor-disclosure")
    return serializer.dumps({"doc_id": document_id, "auditor_id": auditor_id})


def verify_disclosure_token(
    token: str,
    expected_document_id: str,
    *,
    max_age_seconds: int = 300,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Verify signed disclosure token signature, expiration, and document scope."""
    cfg = settings or get_settings()
    serializer = URLSafeTimedSerializer(cfg.confirmation_secret, salt="auditor-disclosure")
    try:
        payload = serializer.loads(token, max_age=max_age_seconds)
    except SignatureExpired as exc:
        raise AppError(
            code="DISCLOSURE_TOKEN_EXPIRED",
            message="Disclosure token has expired",
            status_code=status.HTTP_403_FORBIDDEN,
        ) from exc
    except BadSignature as exc:
        raise AppError(
            code="INVALID_DISCLOSURE_TOKEN",
            message="Invalid disclosure token",
            status_code=status.HTTP_403_FORBIDDEN,
        ) from exc

    if payload.get("doc_id") != expected_document_id:
        raise AppError(
            code="DISCLOSURE_SCOPE_MISMATCH",
            message="Disclosure token is not valid for this document",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return dict(payload)
