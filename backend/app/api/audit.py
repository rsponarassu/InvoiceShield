from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db_session
from app.models.entities import AnchorBatch, AuditEvent
from app.services.audit import anchor_pending, merkle_proof, verify_events, verify_proof

router = APIRouter(prefix="/audit", tags=["audit"])
DbSession = Annotated[Session, Depends(get_db_session)]


@router.get("/events")
def list_events(session: DbSession, invoice_id: str | None = None) -> list[dict[str, object]]:
    query = select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id)
    if invoice_id:
        query = query.where(AuditEvent.invoice_id == invoice_id)
    return [_event_out(session, event) for event in session.scalars(query).all()]


def _event_out(session: Session, event: AuditEvent) -> dict[str, object]:
    batch = session.get(AnchorBatch, event.batch_id) if event.batch_id else None
    return {
        "id": event.id,
        "invoice_id": event.invoice_id,
        "event_type": event.event_type,
        "payload_hash": event.payload_hash,
        "prev_hash": event.prev_hash,
        "event_hash": event.event_hash,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "batch_id": event.batch_id,
        "merkle_root": batch.merkle_root if batch else None,
        "tx_ref": batch.tx_ref if batch else None,
    }


@router.get("/proof/{event_id}")
def get_proof(event_id: str, session: DbSession) -> dict[str, object]:
    event = session.get(AuditEvent, event_id)
    if event is None:
        raise HTTPException(404, "Audit event not found.")
    if event.batch_id is None:
        raise HTTPException(409, "Event has not been anchored yet.")
    batch = session.get(AnchorBatch, event.batch_id)
    members = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.batch_id == event.batch_id)
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ).all()
    hashes = [member.event_hash for member in members]
    proof = merkle_proof(hashes, next(i for i, item in enumerate(members) if item.id == event_id))
    return {
        "event_id": event.id,
        "leaf_hash": event.event_hash,
        "proof": proof,
        "merkle_root": batch.merkle_root,
        "valid": verify_proof(event.event_hash, proof, batch.merkle_root),
    }


class VerifyRequest(BaseModel):
    event_id: str | None = None


@router.post("/verify")
def verify(request: VerifyRequest, session: DbSession) -> dict[str, object]:
    result = verify_events(session)
    if request.event_id:
        event = session.get(AuditEvent, request.event_id)
        result["event_found"] = event is not None
        if event and event.batch_id:
            proof = get_proof(request.event_id, session)
            result["proof_valid"] = proof["valid"]
        else:
            result["proof_valid"] = False
    return result


@router.post("/anchor")
def manual_anchor(session: DbSession) -> dict[str, object]:
    batch = anchor_pending(session)
    if batch is None:
        return {"anchored": False, "message": "No unanchored events."}
    session.commit()
    return {
        "anchored": True,
        "batch_id": batch.id,
        "merkle_root": batch.merkle_root,
        "tx_ref": batch.tx_ref,
    }


@router.post("/tamper-test")
def tamper_test(session: DbSession, event_id: str | None = None) -> dict[str, object]:
    event = (
        session.get(AuditEvent, event_id)
        if event_id
        else session.scalar(select(AuditEvent).order_by(AuditEvent.created_at).limit(1))
    )
    if event is None:
        raise HTTPException(404, "No audit event is available to tamper with.")
    event.payload_hash = "0" * 64 if event.payload_hash != "0" * 64 else "f" * 64
    session.commit()
    return {"tampered_event_id": event.id, "verification": verify_events(session)}
