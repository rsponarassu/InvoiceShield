from __future__ import annotations

from typing import Protocol

from sqlalchemy.orm import Session

from app.models.entities import AnchorBatch


class LedgerBackend(Protocol):
    def state(self, session: Session, commitment: str) -> str | None: ...

    def finance(self, session: Session, commitment: str, lender_ref: str) -> bool: ...

    def anchor_audit_root(self, session: Session, merkle_root: str) -> AnchorBatch: ...
