"""Tamper-evident audit trail, Merkle anchoring, proof generation, verification, and tamper demo."""

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import AuthenticatedUser, require_roles
from app.engines.audit import (
    anchor_pending_events,
    get_event_proof,
    tamper_event_payload,
    verify_audit_chain,
    verify_merkle_proof,
)
from app.ledger.factory import get_ledger_backend
from app.models.ledger import AuditEvent
from app.schemas.auth import UserRole
from app.schemas.common import ErrorEnvelope

router = APIRouter(prefix="/audit", tags=["audit"])

_ANY_ROLE = (UserRole.SUPPLIER, UserRole.BUYER, UserRole.LENDER, UserRole.AUDITOR)


@router.get(
    "/events",
    summary="List hash-chained audit events (optionally filtered by invoice_id)",
    responses={401: {"model": ErrorEnvelope, "description": "Unauthorized"}},
)
def list_audit_events(
    invoice_id: str | None = Query(default=None),
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return ordered audit events with payload_hash, prev_hash, event_hash, and batch_id."""
    stmt = select(AuditEvent).order_by(AuditEvent.seq.asc())
    if invoice_id:
        stmt = stmt.where(AuditEvent.invoice_id == invoice_id)
    events = list(db.scalars(stmt))
    return {
        "events": [
            {
                "id": ev.id,
                "seq": ev.seq,
                "invoice_id": ev.invoice_id,
                "type": ev.event_type,
                "payload": ev.payload,
                "payload_hash": ev.payload_hash,
                "prev_hash": ev.prev_hash,
                "event_hash": ev.event_hash,
                "batch_id": ev.batch_id,
                "created_at": ev.created_at,
            }
            for ev in events
        ],
        "total": len(events),
    }


@router.post(
    "/anchor",
    summary="Batch unanchored audit events into a Merkle root and anchor to ledger",
    responses={
        409: {"model": ErrorEnvelope, "description": "No unanchored events available"},
    },
)
def anchor_audit_batch(
    _user: AuthenticatedUser = Depends(require_roles(UserRole.AUDITOR, UserRole.LENDER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Build Merkle tree over pending audit events and anchor root onto active LedgerBackend."""
    ledger = get_ledger_backend(db)
    try:
        result = anchor_pending_events(db, ledger)
    except ValueError as exc:
        raise AppError(
            code="NO_PENDING_EVENTS",
            message=str(exc),
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    return {
        "batch_id": result.batch_id,
        "merkle_root": result.merkle_root,
        "event_count": result.event_count,
        "from_seq": result.from_seq,
        "to_seq": result.to_seq,
        "tx_ref": result.tx_ref,
        "backend": result.backend,
    }


@router.get(
    "/proof/{event_id}",
    summary="Get Merkle inclusion proof for an anchored audit event",
    responses={
        404: {"model": ErrorEnvelope, "description": "Audit event not found"},
        409: {"model": ErrorEnvelope, "description": "Event is not anchored in a batch yet"},
    },
)
def read_audit_proof(
    event_id: str,
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return Merkle proof path and verification result for the specified event."""
    ledger = get_ledger_backend(db)
    try:
        return get_event_proof(db, event_id, ledger=ledger)
    except LookupError as exc:
        raise AppError(
            code="AUDIT_EVENT_NOT_FOUND",
            message=str(exc),
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc
    except ValueError as exc:
        raise AppError(
            code="EVENT_NOT_ANCHORED",
            message=str(exc),
            status_code=status.HTTP_409_CONFLICT,
        ) from exc


@router.post(
    "/verify",
    summary="Verify the full audit hash chain or a specific Merkle proof",
    responses={401: {"model": ErrorEnvelope, "description": "Unauthorized"}},
)
def verify_audit_route(
    payload: dict[str, Any] | None = Body(
        default=None,
        examples=[{"event_hash": None, "proof": None, "merkle_root": None}],
    ),
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Verify full hash chain + anchored Merkle roots (or a submitted proof object)."""
    ledger = get_ledger_backend(db)
    if payload and payload.get("event_hash") and payload.get("merkle_root") is not None:
        proof_ok = verify_merkle_proof(
            event_hash_hex=str(payload["event_hash"]),
            proof=list(payload.get("proof") or []),
            merkle_root_hex=str(payload["merkle_root"]),
        )
        chain_res = verify_audit_chain(db, ledger=ledger)
        return {
            "proof_valid": proof_ok,
            "chain_valid": chain_res["valid"],
            "valid": proof_ok and chain_res["valid"],
            **chain_res,
        }
    return verify_audit_chain(db, ledger=ledger)


@router.get(
    "/chain-status",
    summary="Inspect tamper-evident audit hash chain and anchor status",
)
def get_audit_chain_status(
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Recompute all payload hashes, chain links, and anchored Merkle roots."""
    ledger = get_ledger_backend(db)
    return verify_audit_chain(db, ledger=ledger)


@router.post(
    "/tamper-test",
    summary="Demo-only endpoint mutating a stored audit payload so verification fails",
    responses={
        403: {"model": ErrorEnvelope, "description": "Disabled when DEMO_MODE=false"},
        404: {"model": ErrorEnvelope, "description": "Audit event not found"},
    },
)
def tamper_audit_test(
    payload: dict[str, str] | None = Body(
        default=None,
        examples=[{"event_id": "", "tamper_note": "SIMULATED_DB_TAMPER"}],
    ),
    _user: AuthenticatedUser = Depends(require_roles(*_ANY_ROLE)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Corrupt an audit event payload (DEMO_MODE=true only) to demonstrate tamper detection."""
    settings = get_settings()
    if not settings.demo_mode:
        raise AppError(
            code="TAMPER_TEST_DISABLED",
            message="Tamper test endpoint is disabled outside DEMO_MODE",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    event_id = (payload or {}).get("event_id") or None
    note = (payload or {}).get("tamper_note") or "TAMPERED_BY_DEMO"
    try:
        ev = tamper_event_payload(db, event_id=event_id, tamper_note=note)
    except LookupError as exc:
        raise AppError(
            code="AUDIT_EVENT_NOT_FOUND",
            message=str(exc),
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc
    return {
        "tampered": True,
        "event_id": ev.id,
        "seq": ev.seq,
        "note": note,
    }
