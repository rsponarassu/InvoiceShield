from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.factory import get_ledger_backend
from app.models.entities import AnchorBatch, AuditEvent, new_id


def utc_now() -> datetime:
    return datetime.now(UTC)


def timestamp_text(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def canonical_payload(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def hash_payload(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_payload(payload).encode("utf-8")).hexdigest()


def event_digest(prev_hash: str | None, payload_hash: str, event_type: str, timestamp: str) -> str:
    raw = f"{prev_hash or ''}|{payload_hash}|{event_type}|{timestamp}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def append_event(
    session: Session, invoice_id: str | None, event_type: str, payload: dict[str, Any]
) -> AuditEvent:
    previous = session.scalar(
        select(AuditEvent)
        .where(AuditEvent.invoice_id == invoice_id)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(1)
    )
    created = utc_now()
    stamp = timestamp_text(created)
    digest = hash_payload(payload)
    event = AuditEvent(
        id=new_id(),
        invoice_id=invoice_id,
        event_type=event_type,
        payload_hash=digest,
        prev_hash=previous.event_hash if previous else None,
        event_hash=event_digest(
            previous.event_hash if previous else None, digest, event_type, stamp
        ),
        created_at=created,
        payload=canonical_payload(payload),
    )
    session.add(event)
    session.flush()
    return event


def merkle_root(event_hashes: list[str]) -> str:
    if not event_hashes:
        raise ValueError("Cannot build an empty Merkle tree")
    level = [bytes.fromhex(value) for value in event_hashes]
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [hashlib.sha256(level[i] + level[i + 1]).digest() for i in range(0, len(level), 2)]
    return level[0].hex()


def merkle_proof(event_hashes: list[str], index: int) -> list[dict[str, str]]:
    if not 0 <= index < len(event_hashes):
        raise IndexError("Merkle leaf index out of range")
    level = [bytes.fromhex(value) for value in event_hashes]
    proof: list[dict[str, str]] = []
    pos = index
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        sibling = pos ^ 1
        proof.append({"hash": level[sibling].hex(), "side": "left" if sibling < pos else "right"})
        level = [hashlib.sha256(level[i] + level[i + 1]).digest() for i in range(0, len(level), 2)]
        pos //= 2
    return proof


def verify_proof(leaf_hash: str, proof: list[dict[str, str]], root: str) -> bool:
    current = bytes.fromhex(leaf_hash)
    try:
        for node in proof:
            sibling = bytes.fromhex(node["hash"])
            current = hashlib.sha256(
                sibling + current if node["side"] == "left" else current + sibling
            ).digest()
        return current.hex() == root
    except (ValueError, KeyError):
        return False


def verify_events(session: Session) -> dict[str, Any]:
    events = session.scalars(
        select(AuditEvent).order_by(AuditEvent.invoice_id, AuditEvent.created_at, AuditEvent.id)
    ).all()
    errors: list[str] = []
    last: dict[str | None, str] = {}
    for event in events:
        if event.created_at is None or event.payload is None:
            errors.append(f"{event.id}: missing timestamp or payload")
            continue
        expected_prev = last.get(event.invoice_id)
        if not (event.invoice_id is None and event.prev_hash is None) and (
            event.prev_hash != expected_prev
        ):
            errors.append(f"{event.id}: previous hash mismatch")
        if hashlib.sha256(event.payload.encode("utf-8")).hexdigest() != event.payload_hash:
            errors.append(f"{event.id}: payload hash mismatch")
        digest = event_digest(
            event.prev_hash, event.payload_hash, event.event_type, timestamp_text(event.created_at)
        )
        if digest != event.event_hash:
            errors.append(f"{event.id}: event hash mismatch")
        last[event.invoice_id] = event.event_hash
    batches = session.scalars(select(AnchorBatch).order_by(AnchorBatch.anchored_at)).all()
    for batch in batches:
        members = session.scalars(
            select(AuditEvent)
            .where(AuditEvent.batch_id == batch.id)
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ).all()
        if not members or merkle_root([x.event_hash for x in members]) != batch.merkle_root:
            errors.append(f"{batch.id}: Merkle root mismatch")
        local_ref = batch.tx_ref == f"local:{batch.merkle_root}"
        chain_ref = (
            isinstance(batch.tx_ref, str)
            and batch.tx_ref.startswith("0x")
            and len(batch.tx_ref) == 66
        )
        if not (local_ref or chain_ref):
            errors.append(f"{batch.id}: anchor reference is invalid")
    return {
        "valid": not errors,
        "event_count": len(events),
        "batch_count": len(batches),
        "errors": errors,
    }


def anchor_pending(session: Session) -> AnchorBatch | None:
    events = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.batch_id.is_(None))
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ).all()
    if not events:
        return None
    root = merkle_root([event.event_hash for event in events])
    batch = get_ledger_backend().anchor_audit_root(session, root)
    for event in events:
        event.batch_id = batch.id
    session.flush()
    return batch
