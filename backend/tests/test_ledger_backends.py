from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from web3 import Web3

from app.ledger.hardhat import HardhatBackend
from app.ledger.local import LocalLedgerBackend
from app.models import Base

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"


@pytest.fixture(scope="module")
def hardhat_backend() -> Iterator[HardhatBackend]:
    cli = CONTRACTS / "node_modules" / "hardhat" / "internal" / "cli" / "cli.js"
    if not cli.exists():
        pytest.skip("Hardhat dependencies are not installed in contracts/node_modules.")
    npm_bin = shutil.which("npm")
    if npm_bin is None:
        pytest.skip("npm is not available in PATH.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    rpc_url = f"http://127.0.0.1:{port}"
    popen_kwargs: dict[str, object] = {
        "cwd": CONTRACTS,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform != "win32":
        popen_kwargs["start_new_session"] = True
    process = subprocess.Popen(
        ["node", str(cli), "node", "--hostname", "127.0.0.1", "--port", str(port)],
        **popen_kwargs,
    )
    web3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 2}))
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and process.poll() is None:
            if web3.is_connected():
                break
            time.sleep(0.2)
        assert web3.is_connected(), "Hardhat node did not start"
        subprocess.run(
            [npm_bin, "run", "deploy:local"],
            cwd=CONTRACTS,
            check=True,
            capture_output=True,
            text=True,
            env={**os.environ, "INVOICESHIELD_HARDHAT_RPC_URL": rpc_url},
        )
        deployment = json.loads(
            (CONTRACTS / "deployments" / "localhost.json").read_text(encoding="utf-8")
        )
        addresses = deployment["contracts"]
        yield HardhatBackend(
            rpc_url=rpc_url,
            lien_registry_address=addresses["LienRegistry"],
            audit_anchor_address=addresses["AuditAnchor"],
        )
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        (CONTRACTS / "deployments" / "localhost.json").unlink(missing_ok=True)


@pytest.fixture(params=["local", "hardhat"])
def ledger(request: pytest.FixtureRequest):
    if request.param == "hardhat":
        return request.getfixturevalue("hardhat_backend")
    return LocalLedgerBackend()


def test_shared_lien_and_anchor_semantics(ledger) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine, expire_on_commit=False) as session:
            commitment = secrets.token_hex(32)
            assert ledger.state(session, commitment) is None
            assert ledger.finance(session, commitment, "synthetic-lender-a") is True
            assert ledger.state(session, commitment) == "Financed"
            assert ledger.finance(session, commitment, "synthetic-lender-b") is False

            root = secrets.token_hex(32)
            batch = ledger.anchor_audit_root(session, root)
            session.commit()
            assert batch.merkle_root == root
            assert batch.tx_ref
            if isinstance(ledger, LocalLedgerBackend):
                assert batch.tx_ref == f"local:{root}"
            else:
                assert batch.tx_ref.startswith("0x")
    finally:
        engine.dispose()
