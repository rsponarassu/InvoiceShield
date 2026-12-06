from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import AnchorBatch, new_id


class HardhatBackend:
    """Ledger adapter for the deployed InvoiceShield Hardhat contracts.

    Web3 and contract clients can be injected to keep the backend straightforward to
    test without a running node. Otherwise, ABIs are loaded from Hardhat artifacts.
    """

    _STATE_NAMES = {0: None, 1: "Financed", 2: "Settled", 3: "Disputed"}
    _STATE_FUNCTIONS = ("stateOf", "getState", "lienState", "getLien", "liens")
    _FINANCE_FUNCTIONS = ("finance", "createLien", "registerLien")
    _ANCHOR_FUNCTIONS = ("anchor", "anchorRoot", "recordRoot", "anchorAuditRoot")

    def __init__(
        self,
        rpc_url: str | None = None,
        lien_registry_address: str | None = None,
        audit_anchor_address: str | None = None,
        *,
        web3: Any | None = None,
        lien_registry: Any | None = None,
        audit_anchor: Any | None = None,
        artifact_dir: str | Path | None = None,
        timeout: float = 120,
    ) -> None:
        self.rpc_url = rpc_url
        self.lien_registry_address = lien_registry_address
        self.audit_anchor_address = audit_anchor_address
        self.timeout = timeout
        self.web3 = web3
        self.lien_registry = lien_registry
        self.audit_anchor = audit_anchor
        self.artifact_dir = Path(artifact_dir) if artifact_dir else None

    def _ensure_clients(self) -> None:
        if self.web3 is None:
            if not self.rpc_url:
                raise ValueError("rpc_url is required when Web3 is not injected")
            try:
                from web3 import Web3
            except ImportError as exc:
                raise RuntimeError("HardhatBackend requires web3.py (install web3>=7,<8)") from exc
            self.web3 = Web3(
                Web3.HTTPProvider(self.rpc_url, request_kwargs={"timeout": self.timeout})
            )
        connected = getattr(self.web3, "is_connected", None)
        if callable(connected) and not connected():
            raise ConnectionError(
                f"Hardhat JSON-RPC is unreachable: {self.rpc_url or 'injected client'}"
            )
        if self.lien_registry is None:
            if not self.lien_registry_address:
                raise ValueError("lien_registry_address is required")
            self.lien_registry = self._contract("LienRegistry", self.lien_registry_address)
        if self.audit_anchor is None:
            if not self.audit_anchor_address:
                raise ValueError("audit_anchor_address is required")
            self.audit_anchor = self._contract("AuditAnchor", self.audit_anchor_address)

    def _contract(self, name: str, address: str) -> Any:
        artifact_dir = (
            self.artifact_dir
            or Path(__file__).resolve().parents[3] / "contracts" / "artifacts" / "contracts"
        )
        candidates = list(artifact_dir.glob(f"**/{name}.sol/{name}.json"))
        if not candidates:
            raise FileNotFoundError(
                f"No compiled {name} artifact found under {artifact_dir}; compile contracts first"
            )
        with candidates[0].open(encoding="utf-8") as artifact_file:
            abi = json.load(artifact_file)["abi"]
        return self.web3.eth.contract(address=self.web3.to_checksum_address(address), abi=abi)

    @staticmethod
    def _commitment(value: str) -> bytes:
        normalized = value.removeprefix("0x")
        try:
            raw = bytes.fromhex(normalized)
        except ValueError as exc:
            raise ValueError("commitment must be a 32-byte hexadecimal fingerprint") from exc
        if len(raw) != 32:
            raise ValueError("commitment must be a 32-byte hexadecimal fingerprint")
        return raw

    @staticmethod
    def _root(value: str) -> bytes:
        normalized = value.removeprefix("0x")
        try:
            raw = bytes.fromhex(normalized)
        except ValueError as exc:
            raise ValueError("merkle_root must be a 32-byte hexadecimal hash") from exc
        if len(raw) != 32:
            raise ValueError("merkle_root must be a 32-byte hexadecimal hash")
        return raw

    @staticmethod
    def _function(contract: Any, names: tuple[str, ...], argument_count: int) -> Any:
        functions = contract.functions
        for name in names:
            fn = getattr(functions, name, None)
            if fn is None:
                continue
            # Some Web3 contract namespaces expose unknown functions dynamically;
            # ensure an ABI entry exists before selecting one of those names.
            abi = getattr(contract, "abi", None)
            if abi is not None and not any(
                item.get("type") == "function"
                and item.get("name") == name
                and len(item.get("inputs", [])) == argument_count
                for item in abi
            ):
                continue
            return fn
        raise RuntimeError(f"Contract ABI has no supported function among {', '.join(names)}")

    @classmethod
    def _normalize_state(cls, raw: Any) -> str | None:
        if isinstance(raw, (tuple, list)):
            raw = raw[0] if raw else 0
        if isinstance(raw, str):
            value = raw.strip().lower()
            named = {
                "none": None,
                "financed": "Financed",
                "settled": "Settled",
                "disputed": "Disputed",
            }
            if value in named:
                return named[value]
            try:
                raw = int(value, 0)
            except ValueError as exc:
                raise RuntimeError(f"Unknown lien state returned by contract: {raw!r}") from exc
        try:
            return cls._STATE_NAMES[int(raw)]
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(f"Unknown lien state returned by contract: {raw!r}") from exc

    @staticmethod
    def _wait(receipt: Any) -> None:
        status = (
            receipt.get("status") if isinstance(receipt, dict) else getattr(receipt, "status", None)
        )
        if status is not None and int(status) != 1:
            raise RuntimeError("Hardhat transaction reverted")

    def _send(self, contract: Any, fn: Any) -> Any:
        if hasattr(fn, "transact"):
            eth = getattr(self.web3, "eth", None)
            account = getattr(eth, "default_account", None)
            if not account:
                accounts = getattr(eth, "accounts", [])
                if accounts:
                    account = accounts[0]
            transaction = {"from": account} if account else {}
            tx_hash = fn.transact(transaction)
        else:
            raise RuntimeError("Selected contract function cannot submit a transaction")
        receipt = self.web3.eth.wait_for_transaction_receipt(tx_hash, timeout=self.timeout)
        self._wait(receipt)
        return receipt

    @staticmethod
    def _hash_hex(value: Any) -> str:
        if isinstance(value, str):
            return value
        return "0x" + bytes(value).hex()

    def state(self, session: Session, commitment: str) -> str | None:
        # Chain is authoritative; the DB is not a stale state cache.
        del session
        self._ensure_clients()
        fn = self._function(self.lien_registry, self._STATE_FUNCTIONS, 1)(
            self._commitment(commitment)
        )
        return self._normalize_state(fn.call())

    def finance(self, session: Session, commitment: str, lender_ref: str) -> bool:
        self._ensure_clients()
        commitment_bytes = self._commitment(commitment)
        existing = self.state(session, commitment)
        if existing is not None:
            return False
        lender_ref_bytes = self.web3.keccak(text=lender_ref.strip())
        fn = self._function(self.lien_registry, self._FINANCE_FUNCTIONS, 2)(
            commitment_bytes, lender_ref_bytes
        )
        try:
            self._send(self.lien_registry, fn)
            return True
        except Exception:
            # Covers concurrent lenders: after a failed/reverted transaction, the
            # on-chain state decides whether this was a duplicate-finance conflict.
            if self.state(session, commitment) is not None:
                return False
            raise

    def anchor_audit_root(self, session: Session, merkle_root: str) -> AnchorBatch:
        self._ensure_clients()
        root_bytes = self._root(merkle_root)
        fn = self._function(self.audit_anchor, self._ANCHOR_FUNCTIONS, 1)(root_bytes)
        receipt = self._send(self.audit_anchor, fn)
        tx_hash = (
            receipt.get("transactionHash")
            if isinstance(receipt, dict)
            else getattr(receipt, "transactionHash", None)
        )
        batch = AnchorBatch(
            id=new_id(),
            merkle_root=merkle_root.removeprefix("0x").lower(),
            anchored_at=datetime.now(UTC),
            tx_ref=self._hash_hex(tx_hash) if tx_hash is not None else None,
        )
        session.add(batch)
        session.flush()
        return batch
