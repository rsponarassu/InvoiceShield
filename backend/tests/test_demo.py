from __future__ import annotations

import base64
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.models.entities import Invoice, Lien


@pytest.fixture
def demo_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'demo.db'}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "encrypted"))
    monkeypatch.setenv(
        "INVOICESHIELD_WRAPPING_KEY_BASE64", base64.b64encode(b"d" * 32).decode("ascii")
    )
    monkeypatch.setenv("INVOICESHIELD_FINGERPRINT_PEPPER", "demo-test-pepper" * 5)
    monkeypatch.setenv("INVOICESHIELD_CONFIRMATION_SIGNING_SECRET", "demo-test-signing-secret" * 3)
    monkeypatch.setenv("INVOICESHIELD_LEDGER_BACKEND", "local")
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        get_engine.cache_clear()
        get_settings.cache_clear()


def test_seed_is_idempotent_offer_ready_and_reset_preserves_non_demo_records(
    demo_client: TestClient, tmp_path: Path
) -> None:
    first = demo_client.post("/api/demo/seed")
    assert first.status_code == 200, first.text
    seeded = first.json()
    assert seeded["created"] is True
    assert seeded["status"] == "OFFERED"
    assert seeded["invoice_number"] == "INV-SYN-M8-001"
    assert seeded["label"].startswith("SYNTHETIC DEMO DATA")

    repeated = demo_client.post("/api/demo/seed")
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["created"] is False
    assert repeated.json()["invoice_id"] == seeded["invoice_id"]
    queue = demo_client.get("/api/lenders/queue")
    assert any(row["id"] == seeded["invoice_id"] for row in queue.json())

    storage_files = list((tmp_path / "encrypted").glob("*.enc"))
    assert len(storage_files) == 3
    financed = demo_client.post(
        f"/api/invoices/{seeded['invoice_id']}/finance", json={"lender_ref": "Lender A"}
    )
    assert financed.status_code == 200, financed.text
    unrelated_id = "manual-synthetic-fixture"
    with Session(get_engine()) as session:
        session.add(
            Invoice(
                id=unrelated_id,
                invoice_number="INV-SYN-USER-001",
                status="SUBMITTED",
                currency="INR",
                extraction_confidence="low",
            )
        )
        session.commit()

    reset = demo_client.post("/api/demo/reset")
    assert reset.status_code == 200, reset.text
    payload = reset.json()
    assert payload["deleted_seed_invoices"] == 1
    assert payload["removed_encrypted_documents"] == 3
    assert payload["preserved_audit_events"] >= 4
    assert not list((tmp_path / "encrypted").glob("*.enc"))
    assert demo_client.get(f"/api/invoices/{seeded['invoice_id']}").status_code == 404
    assert demo_client.get(f"/api/invoices/{unrelated_id}").status_code == 200
    with Session(get_engine()) as session:
        assert session.query(Lien).count() == 0
    events = demo_client.get("/api/audit/events").json()
    assert any(event["invoice_id"] is None for event in events)

    empty_reset = demo_client.post("/api/demo/reset")
    assert empty_reset.status_code == 200
    assert empty_reset.json()["deleted_seed_invoices"] == 0


def test_demo_seed_and_reset_are_disabled_outside_development_or_test(
    demo_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seeded = demo_client.post("/api/demo/seed")
    assert seeded.status_code == 200, seeded.text

    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    try:
        assert demo_client.post("/api/demo/seed").status_code == 403
        assert demo_client.post("/api/demo/reset").status_code == 403
        assert demo_client.get(f"/api/invoices/{seeded.json()['invoice_id']}").status_code == 200
    finally:
        monkeypatch.setenv("ENVIRONMENT", "development")
        get_settings.cache_clear()
