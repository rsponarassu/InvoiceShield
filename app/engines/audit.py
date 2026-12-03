"""Tamper-evident hash-chained audit log, Merkle batching, proofs, and verification."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.base import LedgerBackend
from app.models.ledger import AnchorBatch, AuditEvent

GENESIS_PREV_HASH = "0" * 64


def canonical_json(data: Any) -> str:
    """Serialize payload deterministically for hashing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)


def compute_payload_hash(payload: dict[str, Any]) -> str:
    """Compute SHA-256 hex digest of canonical JSON payload."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def compute_event_hash(
    *,
    prev_hash: str,
    payload_hash: str,
    event_type: str,
    created_at: str,
) -> str:
    """Compute SHA256(prev_hash | payload_hash | type | created_at)."""
    preimage = f"{prev_hash}|{payload_hash}|{event_type}|{created_at}"
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


def merkle_leaf_hash(event_hash_hex: str) -> bytes:
    """Compute domain-separated leaf hash SHA256(0x00 || event_hash_bytes)."""
    return hashlib.sha256(b"\x00" + bytes.fromhex(event_hash_hex)).digest()


def merkle_node_hash(left: bytes, right: bytes) -> bytes:
    """Compute domain-separated internal node hash SHA256(0x01 || left || right)."""
    return hashlib.sha256(b"\x01" + left + right).digest()


def build_merkle_tree(
    event_hashes: list[str],
) -> tuple[str, list[list[dict[str, str]]]]:
    """Build a Merkle tree (odd last node promoted unchanged) and return (root_hex, proofs)."""
    if not event_hashes:
        raise ValueError("Cannot build Merkle tree from empty event list")

    level: list[bytes] = [merkle_leaf_hash(h) for h in event_hashes]
    # Track proof steps for each original leaf index
    proofs: list[list[dict[str, str]]] = [[] for _ in event_hashes]
    # Track which original leaf indices belong to each node at current level
    groups: list[list[int]] = [[i] for i in range(len(event_hashes))]

    while len(level) > 1:
        next_level: list[bytes] = []
        next_groups: list[list[int]] = []
        i = 0
        while i < len(level):
            if i + 1 < len(level):
                left_hash = level[i]
                right_hash = level[i + 1]
                left_indices = groups[i]
                right_indices = groups[i + 1]

                for idx in left_indices:
                    proofs[idx].append({"position": "right", "hash": right_hash.hex()})
                for idx in right_indices:
                    proofs[idx].append({"position": "left", "hash": left_hash.hex()})

                next_level.append(merkle_node_hash(left_hash, right_hash))
                next_groups.append(left_indices + right_indices)
                i += 2
            else:
                # Odd last node promoted unchanged
                next_level.append(level[i])
                next_groups.append(groups[i])
                i += 1
        level = next_level
        groups = next_groups

    return level[0].hex(), proofs


def verify_merkle_proof(
    *,
    event_hash_hex: str,
    proof: list[dict[str, str]],
    merkle_root_hex: str,
) -> bool:
    """Verify an inclusion proof from leaf event_hash up to merkle_root."""
    try:
        current = merkle_leaf_hash(event_hash_hex)
        for step in proof:
            sibling = bytes.fromhex(step["hash"])
            pos = step["position"]
            if pos == "right":
                current = merkle_node_hash(current, sibling)
            elif pos == "left":
                current = merkle_node_hash(sibling, current)
            else:
                return False
        return current.hex() == merkle_root_hex
    except Exception:
        return False


def append_audit_event(
    db: Session,
    *,
    invoice_id: str | None,
    event_type: str,
    payload: dict[str, Any],
) -> AuditEvent:
    """Append a tamper-evident AuditEvent linked to the latest event hash."""
    last = db.scalar(select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(1))
    prev_hash = last.event_hash if last is not None else GENESIS_PREV_HASH

    created_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    payload_hash = compute_payload_hash(payload)
    event_hash = compute_event_hash(
        prev_hash=prev_hash,
        payload_hash=payload_hash,
        event_type=event_type,
        created_at=created_at,
    )

    event = AuditEvent(
        id=str(uuid4()),
        invoice_id=invoice_id,
        event_type=event_type,
        payload=payload,
        payload_hash=payload_hash,
        prev_hash=prev_hash,
        event_hash=event_hash,
        created_at=created_at,
    )
    db.add(event)
    db.flush()
    return event


@dataclass(frozen=True)
class AnchorResult:
    """Result of anchoring unbatched AuditEvents."""

    batch_id: str
    merkle_root: str
    event_count: int
    from_seq: int
    to_seq: int
    tx_ref: str
    backend: str


def anchor_pending_events(db: Session, ledger: LedgerBackend) -> AnchorResult:
    """Batch unanchored audit events into a Merkle root and anchor via LedgerBackend."""
    events = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.batch_id.is_(None))
            .order_by(AuditEvent.seq.asc())
        )
    )
    if not events:
        raise ValueError("No unanchored audit events to batch")

    root_hex, _ = build_merkle_tree([ev.event_hash for ev in events])
    batch_id = str(uuid4())
    from_seq = events[0].seq
    to_seq = events[-1].seq

    receipt = ledger.anchor_root(
        batch_id=batch_id,
        merkle_root=root_hex,
        event_count=len(events),
        from_seq=from_seq,
        to_seq=to_seq,
    )
    for ev in events:
        ev.batch_id = batch_id
    db.commit()

    return AnchorResult(
        batch_id=batch_id,
        merkle_root=receipt.merkle_root,
        event_count=len(events),
        from_seq=from_seq,
        to_seq=to_seq,
        tx_ref=receipt.tx_ref,
        backend=receipt.backend,
    )


def get_event_proof(
    db: Session,
    event_id: str,
    ledger: LedgerBackend | None = None,
) -> dict[str, Any]:
    """Generate and verify a Merkle inclusion proof for a single anchored AuditEvent."""
    ev = db.scalar(select(AuditEvent).where(AuditEvent.id == event_id))
    if ev is None:
        raise LookupError(f"AuditEvent {event_id} not found")
    if ev.batch_id is None:
        raise ValueError(f"AuditEvent {event_id} has not been anchored in a batch yet")

    batch = db.scalar(select(AnchorBatch).where(AnchorBatch.id == ev.batch_id))
    if batch is None:
        raise LookupError(f"AnchorBatch {ev.batch_id} not found")

    batch_events = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.batch_id == batch.id)
            .order_by(AuditEvent.seq.asc())
        )
    )
    hashes = [item.event_hash for item in batch_events]
    root_hex, proofs = build_merkle_tree(hashes)
    idx = next(i for i, item in enumerate(batch_events) if item.id == ev.id)
    proof = proofs[idx]
    merkle_ok = (root_hex == batch.merkle_root) and verify_merkle_proof(
        event_hash_hex=ev.event_hash,
        proof=proof,
        merkle_root_hex=batch.merkle_root,
    )
    anchor_ok = ledger.verify_anchor(batch.merkle_root, batch.tx_ref) if ledger else True

    return {
        "event_id": ev.id,
        "seq": ev.seq,
        "event_hash": ev.event_hash,
        "batch_id": batch.id,
        "merkle_root": batch.merkle_root,
        "tx_ref": batch.tx_ref,
        "proof": proof,
        "verified": merkle_ok and anchor_ok,
    }


def verify_audit_chain(db: Session, ledger: LedgerBackend | None = None) -> dict[str, Any]:
    """Verify hash-chain integrity, payload hashes, and anchored Merkle batches."""
    events = list(db.scalars(select(AuditEvent).order_by(AuditEvent.seq.asc())))
    failures: list[dict[str, Any]] = []
    expected_prev = GENESIS_PREV_HASH

    for ev in events:
        actual_payload_hash = compute_payload_hash(ev.payload)
        if actual_payload_hash != ev.payload_hash:
            failures.append(
                {
                    "seq": ev.seq,
                    "event_id": ev.id,
                    "reason": "PAYLOAD_HASH_MISMATCH",
                }
            )
        if ev.prev_hash != expected_prev:
            failures.append(
                {
                    "seq": ev.seq,
                    "event_id": ev.id,
                    "reason": "PREV_HASH_MISMATCH",
                }
            )
        expected_event_hash = compute_event_hash(
            prev_hash=ev.prev_hash,
            payload_hash=ev.payload_hash,
            event_type=ev.event_type,
            created_at=ev.created_at,
        )
        if expected_event_hash != ev.event_hash:
            failures.append(
                {
                    "seq": ev.seq,
                    "event_id": ev.id,
                    "reason": "EVENT_HASH_MISMATCH",
                }
            )
        expected_prev = ev.event_hash

    batches = list(db.scalars(select(AnchorBatch).order_by(AnchorBatch.anchored_at.asc())))
    for batch in batches:
        batch_events = [ev for ev in events if ev.batch_id == batch.id]
        if not batch_events:
            failures.append({"batch_id": batch.id, "reason": "EMPTY_ANCHOR_BATCH"})
            continue
        recomputed_root, _ = build_merkle_tree([ev.event_hash for ev in batch_events])
        if recomputed_root != batch.merkle_root:
            failures.append({"batch_id": batch.id, "reason": "MERKLE_ROOT_MISMATCH"})
        if ledger and not ledger.verify_anchor(batch.merkle_root, batch.tx_ref):
            failures.append({"batch_id": batch.id, "reason": "LEDGER_ANCHOR_MISSING"})

    return {
        "valid": len(failures) == 0,
        "total_events": len(events),
        "anchored_batches": len(batches),
        "head_hash": events[-1].event_hash if events else GENESIS_PREV_HASH,
        "failures": failures,
    }


def tamper_event_payload(
    db: Session,
    *,
    event_id: str | None = None,
    tamper_note: str = "TAMPERED_BY_DEMO",
) -> AuditEvent:
    """Demo-only helper: mutate a stored AuditEvent payload in-place without updating hashes."""
    if event_id:
        ev = db.scalar(select(AuditEvent).where(AuditEvent.id == event_id))
    else:
        ev = db.scalar(select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(1))
    if ev is None:
        raise LookupError("No audit event found to tamper with")

    mutated = dict(ev.payload)
    mutated["_tampered"] = tamper_note
    ev.payload = mutated
    db.commit()
    db.refresh(ev)
    return ev
