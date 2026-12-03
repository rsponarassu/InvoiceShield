"""Encrypted document disclosure token issuance and retrieval endpoints."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import AuthenticatedUser, require_roles
from app.engines.audit import append_audit_event
from app.models.invoice import Document
from app.schemas.auth import UserRole
from app.schemas.common import ErrorEnvelope
from app.services.documents import (
    create_disclosure_token,
    load_decrypted_document,
    verify_disclosure_token,
)

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post(
    "/{document_id}/disclosure-token",
    summary="Issue a time-limited disclosure token for an encrypted document (auditor only)",
    responses={
        403: {"model": ErrorEnvelope, "description": "Requires auditor role"},
        404: {"model": ErrorEnvelope, "description": "Document not found"},
    },
)
def issue_disclosure_token(
    document_id: str,
    user: AuthenticatedUser = Depends(require_roles(UserRole.AUDITOR)),
    db: Session = Depends(get_db),
) -> dict[str, str | int]:
    """Generate a 5-minute signed token granting read access to one encrypted document."""
    doc = db.scalar(select(Document).where(Document.id == document_id))
    if doc is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message=f"Document '{document_id}' not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    token = create_disclosure_token(document_id=doc.id, auditor_id=user.user_id)
    append_audit_event(
        db,
        invoice_id=doc.invoice_id,
        event_type="DISCLOSURE_TOKEN_ISSUED",
        payload={"document_id": doc.id, "auditor_id": user.user_id},
    )
    db.commit()
    return {
        "document_id": doc.id,
        "token": token,
        "url": f"/documents/{doc.id}?token={token}",
        "expires_in_seconds": 300,
    }


@router.get(
    "/{document_id}",
    summary="Decrypt and download an off-chain document using a disclosure token",
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Decrypted PDF bytes"},
        403: {"model": ErrorEnvelope, "description": "Missing, expired, or invalid token"},
        404: {"model": ErrorEnvelope, "description": "Document not found"},
    },
)
def download_disclosed_document(
    document_id: str,
    token: str = Query(..., description="Time-limited signed disclosure token"),
    db: Session = Depends(get_db),
) -> Response:
    """Validate disclosure token, decrypt AES-256-GCM off-chain file, and return PDF."""
    verify_disclosure_token(token, expected_document_id=document_id)
    doc = db.scalar(select(Document).where(Document.id == document_id))
    if doc is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message=f"Document '{document_id}' not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    plaintext = load_decrypted_document(doc)
    return Response(
        content=plaintext,
        media_type=doc.content_type or "application/pdf",
        headers={"Content-Disposition": f'inline; filename="{doc.filename}"'},
    )
