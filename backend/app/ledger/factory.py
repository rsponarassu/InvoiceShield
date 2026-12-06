from __future__ import annotations

import json
from pathlib import Path

from app.core.config import get_settings
from app.ledger.hardhat import HardhatBackend
from app.ledger.local import LocalLedgerBackend


def _deployed_addresses() -> tuple[str | None, str | None]:
    path = Path(__file__).resolve().parents[3] / "contracts" / "deployments" / "localhost.json"
    try:
        contracts = json.loads(path.read_text(encoding="utf-8"))["contracts"]
        return contracts["LienRegistry"], contracts["AuditAnchor"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        return None, None


def get_ledger_backend() -> LocalLedgerBackend | HardhatBackend:
    settings = get_settings()
    mode = settings.ledger_backend.strip().lower()
    if mode not in {"auto", "local", "hardhat"}:
        raise ValueError("INVOICESHIELD_LEDGER_BACKEND must be auto, local, or hardhat")
    if mode == "local":
        return LocalLedgerBackend()
    lien_address, anchor_address = _deployed_addresses()
    lien_address = settings.hardhat_lien_registry_address or lien_address
    anchor_address = settings.hardhat_audit_anchor_address or anchor_address
    if not lien_address or not anchor_address:
        return LocalLedgerBackend()
    backend = HardhatBackend(
        rpc_url=settings.hardhat_rpc_url,
        lien_registry_address=lien_address,
        audit_anchor_address=anchor_address,
    )
    try:
        backend._ensure_clients()
    except (ConnectionError, FileNotFoundError, ImportError, RuntimeError, ValueError):
        return LocalLedgerBackend()
    return backend
