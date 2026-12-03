"""Web3.py EVM LedgerBackend interacting with LienRegistry and AuditAnchor contracts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from web3 import Web3
from web3.exceptions import ContractCustomError, ContractLogicError

from app.core.config import Settings
from app.ledger.base import (
    AlreadyFinancedError,
    AnchorReceipt,
    InvalidLienTransitionError,
    LedgerBackend,
    LienState,
    LienStatus,
)

LIEN_REGISTRY_ABI: list[dict[str, Any]] = [
    {
        "inputs": [{"internalType": "bytes32", "name": "commitment", "type": "bytes32"}],
        "name": "checkLien",
        "outputs": [
            {"internalType": "uint8", "name": "state", "type": "uint8"},
            {"internalType": "bool", "name": "exists", "type": "bool"},
            {"internalType": "uint256", "name": "updatedAt", "type": "uint256"},
        ],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [
            {"internalType": "bytes32", "name": "commitment", "type": "bytes32"},
            {"internalType": "bytes32", "name": "lenderRefHash", "type": "bytes32"},
        ],
        "name": "finance",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [{"internalType": "bytes32", "name": "commitment", "type": "bytes32"}],
        "name": "settle",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [{"internalType": "bytes32", "name": "commitment", "type": "bytes32"}],
        "name": "dispute",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
]

AUDIT_ANCHOR_ABI: list[dict[str, Any]] = [
    {
        "inputs": [
            {"internalType": "bytes32", "name": "batchId", "type": "bytes32"},
            {"internalType": "bytes32", "name": "merkleRoot", "type": "bytes32"},
            {"internalType": "uint256", "name": "eventCount", "type": "uint256"},
            {"internalType": "uint256", "name": "fromSeq", "type": "uint256"},
            {"internalType": "uint256", "name": "toSeq", "type": "uint256"},
        ],
        "name": "anchorRoot",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [{"internalType": "bytes32", "name": "merkleRoot", "type": "bytes32"}],
        "name": "verifyAnchor",
        "outputs": [{"internalType": "bool", "name": "", "type": "bool"}],
        "stateMutability": "view",
        "type": "function",
    },
]

_STATE_MAP = {
    0: LienState.NONE,
    1: LienState.FINANCED,
    2: LienState.SETTLED,
    3: LienState.DISPUTED,
}


def _to_bytes32(hex_or_str: str) -> bytes:
    cleaned = hex_or_str.strip().lower()
    if cleaned.startswith("0x"):
        cleaned = cleaned[2:]
    if len(cleaned) == 64 and all(ch in "0123456789abcdef" for ch in cleaned):
        return bytes.fromhex(cleaned)
    return bytes(Web3.keccak(text=hex_or_str))


class EvmLedgerBackend(LedgerBackend):
    """LedgerBackend backed by LienRegistry and AuditAnchor Solidity contracts."""

    backend_name = "evm"

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        w3: Web3 | None = None,
        lien_registry_address: str | None = None,
        audit_anchor_address: str | None = None,
        sender_address: str | None = None,
        private_key: str | None = None,
    ) -> None:
        if w3 is not None:
            self.w3 = w3
        else:
            rpc_url = settings.evm_rpc_url if settings else "http://127.0.0.1:8545"
            self.w3 = Web3(Web3.HTTPProvider(rpc_url))

        reg_addr = lien_registry_address or (settings.evm_lien_registry_address if settings else "")
        anc_addr = audit_anchor_address or (settings.evm_audit_anchor_address if settings else "")
        if not reg_addr or not anc_addr:
            raise ValueError("EVM contract addresses must be configured for EvmLedgerBackend")

        self.private_key = private_key or (settings.evm_private_key if settings else "")
        if self.private_key:
            acct = self.w3.eth.account.from_key(self.private_key)
            self.sender = acct.address
        elif sender_address:
            self.sender = Web3.to_checksum_address(sender_address)
        else:
            self.sender = self.w3.eth.accounts[0]

        self.registry = self.w3.eth.contract(
            address=Web3.to_checksum_address(reg_addr),
            abi=LIEN_REGISTRY_ABI,
        )
        self.anchor = self.w3.eth.contract(
            address=Web3.to_checksum_address(anc_addr),
            abi=AUDIT_ANCHOR_ABI,
        )

    def _send_tx(self, fn_call: Any) -> str:
        if self.private_key:
            nonce = self.w3.eth.get_transaction_count(self.sender)
            tx = fn_call.build_transaction(
                {
                    "from": self.sender,
                    "nonce": nonce,
                    "gas": 500_000,
                }
            )
            signed = self.w3.eth.account.sign_transaction(tx, self.private_key)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        else:
            tx_hash = fn_call.transact({"from": self.sender})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        if receipt["status"] != 1:
            raise RuntimeError("EVM transaction reverted")
        return receipt["transactionHash"].hex()

    def check_lien(self, commitment: str) -> LienStatus:
        state_idx, exists, updated_ts = self.registry.functions.checkLien(
            _to_bytes32(commitment)
        ).call()
        state = _STATE_MAP.get(int(state_idx), LienState.NONE)
        updated_at = (
            datetime.fromtimestamp(int(updated_ts), tz=UTC) if int(updated_ts) > 0 else None
        )
        return LienStatus(
            commitment=commitment,
            state=state,
            exists=bool(exists),
            updated_at=updated_at,
        )

    def finance(
        self,
        commitment: str,
        lender_ref: str,
        invoice_id: str | None = None,
    ) -> LienStatus:
        del invoice_id  # Invoice metadata never touches the chain
        c_bytes = _to_bytes32(commitment)
        lender_hash = bytes(Web3.keccak(text=lender_ref))
        try:
            self._send_tx(self.registry.functions.finance(c_bytes, lender_hash))
        except (ContractCustomError, ContractLogicError, ValueError, RuntimeError) as exc:
            current = self.check_lien(commitment)
            if current.state != LienState.NONE:
                raise AlreadyFinancedError(current.state) from exc
            raise
        return self.check_lien(commitment)

    def settle(self, commitment: str) -> LienStatus:
        c_bytes = _to_bytes32(commitment)
        try:
            self._send_tx(self.registry.functions.settle(c_bytes))
        except (ContractCustomError, ContractLogicError, ValueError, RuntimeError) as exc:
            current = self.check_lien(commitment)
            raise InvalidLienTransitionError(current.state, LienState.SETTLED) from exc
        return self.check_lien(commitment)

    def dispute(self, commitment: str) -> LienStatus:
        c_bytes = _to_bytes32(commitment)
        try:
            self._send_tx(self.registry.functions.dispute(c_bytes))
        except (ContractCustomError, ContractLogicError, ValueError, RuntimeError) as exc:
            current = self.check_lien(commitment)
            raise InvalidLienTransitionError(current.state, LienState.DISPUTED) from exc
        return self.check_lien(commitment)

    def anchor_root(
        self,
        *,
        batch_id: str,
        merkle_root: str,
        event_count: int,
        from_seq: int,
        to_seq: int,
    ) -> AnchorReceipt:
        tx_hash = self._send_tx(
            self.anchor.functions.anchorRoot(
                _to_bytes32(batch_id),
                _to_bytes32(merkle_root),
                int(event_count),
                int(from_seq),
                int(to_seq),
            )
        )
        return AnchorReceipt(
            merkle_root=merkle_root,
            tx_ref=tx_hash if tx_hash.startswith("0x") else f"0x{tx_hash}",
            backend=self.backend_name,
            anchored_at=datetime.now(UTC),
        )

    def verify_anchor(self, merkle_root: str, tx_ref: str) -> bool:
        del tx_ref
        return bool(self.anchor.functions.verifyAnchor(_to_bytes32(merkle_root)).call())


def deploy_from_hardhat_artifacts(
    w3: Web3,
    artifacts_dir: Path,
) -> tuple[str, str]:
    """Deploy compiled LienRegistry and AuditAnchor artifacts to an EVM node."""
    sender = w3.eth.accounts[0]

    def _deploy(sol_file: str, contract_name: str) -> str:
        artifact_path = artifacts_dir / "src" / sol_file / f"{contract_name}.json"
        if not artifact_path.exists():
            artifact_path = artifacts_dir / sol_file / f"{contract_name}.json"
        data = json.loads(artifact_path.read_text(encoding="utf-8"))
        factory = w3.eth.contract(abi=data["abi"], bytecode=data["bytecode"])
        tx_hash = factory.constructor().transact({"from": sender})
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
        return str(receipt["contractAddress"])

    reg_addr = _deploy("LienRegistry.sol", "LienRegistry")
    anc_addr = _deploy("AuditAnchor.sol", "AuditAnchor")
    return reg_addr, anc_addr
