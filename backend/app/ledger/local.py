from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.entities import AnchorBatch, Lien, new_id


class LocalLedgerBackend:
    """SQLite lien registry; the unique commitment constraint arbitrates finance races."""

    def state(self, session: Session, commitment: str) -> str | None:
        lien = session.scalar(select(Lien).where(Lien.commitment == commitment))
        return lien.state if lien is not None else None

    def finance(self, session: Session, commitment: str, lender_ref: str) -> bool:
        statement = (
            sqlite_insert(Lien)
            .values(commitment=commitment, lender_ref=lender_ref, state="Financed")
            .on_conflict_do_nothing(index_elements=[Lien.commitment])
        )
        result = session.execute(statement)
        return result.rowcount == 1

    def anchor_audit_root(self, session: Session, merkle_root: str) -> AnchorBatch:
        batch = AnchorBatch(
            id=new_id(),
            merkle_root=merkle_root,
            anchored_at=datetime.now(UTC),
            tx_ref=f"local:{merkle_root}",
        )
        session.add(batch)
        session.flush()
        return batch
