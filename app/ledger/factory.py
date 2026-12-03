"""Factory selecting the active LedgerBackend."""

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.ledger.base import LedgerBackend
from app.ledger.local import LocalLedgerBackend


def get_ledger_backend(db: Session, settings: Settings | None = None) -> LedgerBackend:
    """Instantiate configured LedgerBackend (LocalLedgerBackend by default)."""
    cfg = settings or get_settings()
    if cfg.ledger_backend == "local":
        return LocalLedgerBackend(db)
    # Optional EVM backend (M7) falls back cleanly or raises if not configured
    try:
        from app.ledger.evm import EvmLedgerBackend  # type: ignore[import-not-found]

        return EvmLedgerBackend(cfg)
    except ImportError:
        return LocalLedgerBackend(db)
