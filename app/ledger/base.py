"""Ledger backend interface for privacy-preserving lien registry and audit root anchoring."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class LienState(StrEnum):
    """Supported lien states in the registry."""

    NONE = "NONE"
    FINANCED = "FINANCED"
    SETTLED = "SETTLED"
    DISPUTED = "DISPUTED"


class AlreadyFinancedError(Exception):
    """Raised when attempting to finance a commitment that is not in NONE state."""

    def __init__(self, current_state: LienState) -> None:
        super().__init__(f"Commitment is already in state {current_state.value}")
        self.current_state = current_state


class InvalidLienTransitionError(Exception):
    """Raised when attempting an illegal lien state transition."""

    def __init__(self, current_state: LienState, target_state: LienState) -> None:
        super().__init__(
            f"Cannot transition lien from {current_state.value} to {target_state.value}"
        )
        self.current_state = current_state
        self.target_state = target_state


@dataclass(frozen=True)
class LienStatus:
    """Public privacy-preserving lien status (never exposes lender_ref or invoice content)."""

    commitment: str
    state: LienState
    exists: bool
    updated_at: datetime | None = None


@dataclass(frozen=True)
class AnchorReceipt:
    """Receipt returned when anchoring a Merkle root onto a ledger."""

    merkle_root: str
    tx_ref: str
    backend: str
    anchored_at: datetime


class LedgerBackend(ABC):
    """Interface implemented identically by LocalLedgerBackend and EvmLedgerBackend."""

    backend_name: str = "base"

    @abstractmethod
    def check_lien(self, commitment: str) -> LienStatus:
        """Query whether a commitment exists and return only its state (never invoice content)."""

    @abstractmethod
    def finance(
        self,
        commitment: str,
        lender_ref: str,
        invoice_id: str | None = None,
    ) -> LienStatus:
        """Atomically register a FINANCED lien iff current state is NONE."""

    @abstractmethod
    def settle(self, commitment: str) -> LienStatus:
        """Transition a FINANCED lien to SETTLED."""

    @abstractmethod
    def dispute(self, commitment: str) -> LienStatus:
        """Transition a FINANCED lien to DISPUTED."""

    @abstractmethod
    def anchor_root(
        self,
        *,
        batch_id: str,
        merkle_root: str,
        event_count: int,
        from_seq: int,
        to_seq: int,
    ) -> AnchorReceipt:
        """Anchor an audit Merkle root to the ledger and return a transaction reference."""

    @abstractmethod
    def verify_anchor(self, merkle_root: str, tx_ref: str) -> bool:
        """Confirm that a Merkle root and tx_ref exist in the ledger."""
