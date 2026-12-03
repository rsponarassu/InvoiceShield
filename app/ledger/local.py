"""SQL-backed append-only/transactional LocalLedgerBackend."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ledger.base import (
    AlreadyFinancedError,
    AnchorReceipt,
    InvalidLienTransitionError,
    LedgerBackend,
    LienState,
    LienStatus,
)
from app.models.ledger import AnchorBatch, Lien


class LocalLedgerBackend(LedgerBackend):
    """Default offline ledger backed by SQLite/Postgres with atomic transactions."""

    backend_name = "local"

    def __init__(self, db: Session) -> None:
        self.db = db

    def check_lien(self, commitment: str) -> LienStatus:
        row = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
        if row is None:
            return LienStatus(commitment=commitment, state=LienState.NONE, exists=False)
        return LienStatus(
            commitment=row.commitment,
            state=LienState(row.state),
            exists=row.state != LienState.NONE.value,
            updated_at=row.updated_at,
        )

    def finance(
        self,
        commitment: str,
        lender_ref: str,
        invoice_id: str | None = None,
    ) -> LienStatus:
        now = datetime.now(UTC)

        # Fast-path atomic conditional update if a NONE row already exists
        existing = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
        if existing is not None:
            if existing.state != LienState.NONE.value:
                raise AlreadyFinancedError(LienState(existing.state))
            res = self.db.execute(
                update(Lien)
                .where(Lien.commitment == commitment, Lien.state == LienState.NONE.value)
                .values(
                    state=LienState.FINANCED.value,
                    lender_ref=lender_ref,
                    invoice_id=invoice_id,
                    financed_at=now,
                    updated_at=now,
                )
            )
            self.db.commit()
            if res.rowcount != 1:
                self.db.expire_all()
                fresh = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
                state = LienState(fresh.state) if fresh else LienState.FINANCED
                raise AlreadyFinancedError(state)
            return LienStatus(
                commitment=commitment,
                state=LienState.FINANCED,
                exists=True,
                updated_at=now,
            )

        # Atomic insert protected by UNIQUE(commitment)
        lien = Lien(
            id=str(uuid4()),
            commitment=commitment,
            state=LienState.FINANCED.value,
            lender_ref=lender_ref,
            invoice_id=invoice_id,
            financed_at=now,
            created_at=now,
            updated_at=now,
        )
        try:
            self.db.add(lien)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            fresh = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
            state = LienState(fresh.state) if fresh else LienState.FINANCED
            raise AlreadyFinancedError(state) from exc

        return LienStatus(
            commitment=commitment,
            state=LienState.FINANCED,
            exists=True,
            updated_at=now,
        )

    def settle(self, commitment: str) -> LienStatus:
        now = datetime.now(UTC)
        existing = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
        if existing is None:
            raise InvalidLienTransitionError(LienState.NONE, LienState.SETTLED)
        if existing.state != LienState.FINANCED.value:
            raise InvalidLienTransitionError(LienState(existing.state), LienState.SETTLED)

        res = self.db.execute(
            update(Lien)
            .where(Lien.commitment == commitment, Lien.state == LienState.FINANCED.value)
            .values(state=LienState.SETTLED.value, settled_at=now, updated_at=now)
        )
        self.db.commit()
        if res.rowcount != 1:
            fresh = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
            cur = LienState(fresh.state) if fresh else LienState.NONE
            raise InvalidLienTransitionError(cur, LienState.SETTLED)
        return LienStatus(
            commitment=commitment,
            state=LienState.SETTLED,
            exists=True,
            updated_at=now,
        )

    def dispute(self, commitment: str) -> LienStatus:
        now = datetime.now(UTC)
        existing = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
        if existing is None:
            raise InvalidLienTransitionError(LienState.NONE, LienState.DISPUTED)
        if existing.state != LienState.FINANCED.value:
            raise InvalidLienTransitionError(LienState(existing.state), LienState.DISPUTED)

        res = self.db.execute(
            update(Lien)
            .where(Lien.commitment == commitment, Lien.state == LienState.FINANCED.value)
            .values(state=LienState.DISPUTED.value, disputed_at=now, updated_at=now)
        )
        self.db.commit()
        if res.rowcount != 1:
            fresh = self.db.scalar(select(Lien).where(Lien.commitment == commitment))
            cur = LienState(fresh.state) if fresh else LienState.NONE
            raise InvalidLienTransitionError(cur, LienState.DISPUTED)
        return LienStatus(
            commitment=commitment,
            state=LienState.DISPUTED,
            exists=True,
            updated_at=now,
        )

    def anchor_root(
        self,
        *,
        batch_id: str,
        merkle_root: str,
        event_count: int,
        from_seq: int,
        to_seq: int,
    ) -> AnchorReceipt:
        now = datetime.now(UTC)
        tx_ref = f"local-tx-{batch_id[:12]}"
        batch = AnchorBatch(
            id=batch_id,
            merkle_root=merkle_root,
            event_count=event_count,
            from_seq=from_seq,
            to_seq=to_seq,
            tx_ref=tx_ref,
            backend=self.backend_name,
            anchored_at=now,
        )
        self.db.add(batch)
        self.db.commit()
        return AnchorReceipt(
            merkle_root=merkle_root,
            tx_ref=tx_ref,
            backend=self.backend_name,
            anchored_at=now,
        )

    def verify_anchor(self, merkle_root: str, tx_ref: str) -> bool:
        batch = self.db.scalar(
            select(AnchorBatch).where(
                AnchorBatch.merkle_root == merkle_root,
                AnchorBatch.tx_ref == tx_ref,
            )
        )
        return batch is not None
