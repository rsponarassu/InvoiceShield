"""M7 parametrized ledger suite running identical semantics on Local and EVM backends."""

from __future__ import annotations

import shutil
import socket
import subprocess
import time
from collections.abc import Generator
from pathlib import Path
from uuid import uuid4

import pytest
from web3 import Web3

from app.ledger.base import (
    AlreadyFinancedError,
    InvalidLienTransitionError,
    LedgerBackend,
    LienState,
)
from app.ledger.evm import EvmLedgerBackend, deploy_from_hardhat_artifacts
from app.ledger.local import LocalLedgerBackend

_CONTRACTS_DIR = Path(__file__).resolve().parent.parent / "contracts"
_ARTIFACTS_DIR = _CONTRACTS_DIR / "artifacts"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def hardhat_node_url() -> Generator[str, None, None]:
    """Start an ephemeral local Hardhat JSON-RPC node for EVM ledger verification."""
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx or not _ARTIFACTS_DIR.exists():
        pytest.skip("Hardhat artifacts or npx not available")

    port = _free_port()
    proc = subprocess.Popen(
        [npx, "hardhat", "node", "--hostname", "127.0.0.1", "--port", str(port)],
        cwd=str(_CONTRACTS_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    w3 = Web3(Web3.HTTPProvider(url))

    deadline = time.time() + 20.0
    connected = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            if w3.is_connected():
                connected = True
                break
        except Exception:
            pass
        time.sleep(0.25)

    if not connected:
        proc.terminate()
        proc.wait(timeout=5)
        pytest.skip("Could not start Hardhat local node within timeout")

    try:
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture(params=["local", "evm"])
def ledger_backend(
    request: pytest.FixtureRequest,
    test_db_session,
) -> LedgerBackend:
    """Parametrize identical ledger tests over LocalLedgerBackend and EvmLedgerBackend."""
    if request.param == "local":
        return LocalLedgerBackend(test_db_session)

    url = request.getfixturevalue("hardhat_node_url")
    w3 = Web3(Web3.HTTPProvider(url))
    reg_addr, anc_addr = deploy_from_hardhat_artifacts(w3, _ARTIFACTS_DIR)
    return EvmLedgerBackend(
        w3=w3,
        lien_registry_address=reg_addr,
        audit_anchor_address=anc_addr,
    )


def test_ledger_lien_lifecycle_and_double_finance_protection(
    ledger_backend: LedgerBackend,
) -> None:
    """Both Local and EVM backends enforce NONE -> FINANCED -> SETTLED/DISPUTED and block races."""
    c1 = uuid4().hex * 2
    initial = ledger_backend.check_lien(c1)
    assert initial.state == LienState.NONE
    assert initial.exists is False

    financed = ledger_backend.finance(c1, lender_ref="lender-a")
    assert financed.state == LienState.FINANCED
    assert financed.exists is True

    # Second lender attempting same commitment is rejected
    with pytest.raises(AlreadyFinancedError) as exc_info:
        ledger_backend.finance(c1, lender_ref="lender-b")
    assert exc_info.value.current_state == LienState.FINANCED

    settled = ledger_backend.settle(c1)
    assert settled.state == LienState.SETTLED

    with pytest.raises(InvalidLienTransitionError):
        ledger_backend.dispute(c1)

    # Separate commitment can transition FINANCED -> DISPUTED
    c2 = uuid4().hex * 2
    ledger_backend.finance(c2, lender_ref="lender-a")
    disputed = ledger_backend.dispute(c2)
    assert disputed.state == LienState.DISPUTED


def test_ledger_audit_root_anchoring(ledger_backend: LedgerBackend) -> None:
    """Both Local and EVM backends anchor and verify Merkle batch roots identically."""
    batch_id = str(uuid4())
    merkle_root = uuid4().hex * 2
    assert ledger_backend.verify_anchor(merkle_root, "0x" + "0" * 64) is False

    receipt = ledger_backend.anchor_root(
        batch_id=batch_id,
        merkle_root=merkle_root,
        event_count=5,
        from_seq=1,
        to_seq=5,
    )
    assert receipt.merkle_root == merkle_root
    assert receipt.tx_ref
    assert ledger_backend.verify_anchor(merkle_root, receipt.tx_ref) is True
