import base64
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import get_engine
from app.engines.extractor import TextLayerExtractor
from app.engines.fingerprints import fingerprint_invoice
from app.main import app
from scripts.generate_samples import DOCUMENTS, generate_pdf


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'finance.db'}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "encrypted"))
    monkeypatch.setenv("INVOICESHIELD_WRAPPING_KEY_BASE64", base64.b64encode(b"k" * 32).decode())
    monkeypatch.setenv("INVOICESHIELD_FINGERPRINT_PEPPER", "p" * 64)
    monkeypatch.setenv("INVOICESHIELD_CONFIRMATION_SIGNING_SECRET", "c" * 64)
    monkeypatch.setenv("INVOICESHIELD_LEDGER_BACKEND", "local")
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        get_engine.cache_clear()
        get_settings.cache_clear()


def make_pdf(path: Path, changed_number: bool = False, lines: list[str] | None = None) -> bytes:
    document_lines = list(lines if lines is not None else DOCUMENTS["invoice"])
    if changed_number:
        document_lines = [line.replace("INV-SYN-1001", "INV-SYN-1002") for line in document_lines]
    generate_pdf(path, document_lines)
    return path.read_bytes()


def upload(
    client: TestClient, filename: str, contents: bytes, tmp_path: Path, verified: bool = False
) -> dict:
    files = {"invoice": (filename, contents, "application/pdf")}
    if verified:
        po_path = tmp_path / f"{filename}-po.pdf"
        receipt_path = tmp_path / f"{filename}-receipt.pdf"
        generate_pdf(po_path, DOCUMENTS["purchase_order"])
        generate_pdf(receipt_path, DOCUMENTS["delivery_receipt"])
        files["purchase_order"] = ("purchase-order.pdf", po_path.read_bytes(), "application/pdf")
        files["delivery_receipt"] = (
            "delivery-receipt.pdf",
            receipt_path.read_bytes(),
            "application/pdf",
        )
    response = client.post("/api/invoices", files=files)
    assert response.status_code == 201, response.text
    return response.json()


def accept_buyer_confirmation(client: TestClient, invoice_id: str) -> dict:
    issued = client.post(f"/api/invoices/{invoice_id}/confirmation-link")
    assert issued.status_code == 201, issued.text
    path = issued.json()["confirmation_path"]
    token = path.rsplit("/", 1)[-1]
    assert client.get(f"/api/confirm/{token}").status_code == 200
    accepted = client.post(f"/api/confirm/{token}", json={"decision": "accept"})
    assert accepted.status_code == 200, accepted.text
    return accepted.json()


def test_duplicate_uploads_report_exact_and_near_candidates(
    client: TestClient, tmp_path: Path
) -> None:
    original = make_pdf(tmp_path / "first.pdf")
    first = upload(client, "first.pdf", original, tmp_path)
    second = upload(client, "second.pdf", original, tmp_path)
    assert second["deduplication"]["exact_duplicate"] is True

    changed = make_pdf(tmp_path / "near.pdf", changed_number=True)
    near = upload(client, "near.pdf", changed, tmp_path)
    assert near["deduplication"]["possible_duplicate"] is True
    assert near["deduplication"]["similarity"] >= 0.75
    assert near["deduplication"]["exact_duplicate"] is False
    assert near["id"] != first["id"]


def test_lien_registry_and_finance_reject_second_lender_without_invoice_content(
    client: TestClient, tmp_path: Path
) -> None:
    pdf = make_pdf(tmp_path / "finance.pdf")
    invoice = upload(client, "finance.pdf", pdf, tmp_path, verified=True)
    assert invoice["status"] == "VERIFIED"
    accepted = accept_buyer_confirmation(client, invoice["id"])
    assert accepted["status"] == "OFFERED"
    assert accepted["offer"] is not None
    extraction = TextLayerExtractor().extract(pdf)
    commitment, _, _ = fingerprint_invoice(extraction, "p" * 64)

    queue = client.get("/api/lenders/queue")
    assert queue.status_code == 200
    assert any(item["id"] == invoice["id"] for item in queue.json())

    first = client.post(f"/api/invoices/{invoice['id']}/finance", json={"lender_ref": "Lender A"})
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "FINANCED"
    second = client.post(f"/api/invoices/{invoice['id']}/finance", json={"lender_ref": "Lender B"})
    assert second.status_code == 409
    assert "double financing is blocked" in second.json()["detail"]

    registry = client.get("/api/registry/check", params={"commitment": commitment})
    assert registry.status_code == 200
    assert registry.json() == {"matched": True, "state": "Financed"}
    assert "invoice_id" not in registry.json()
    assert "supplier_name" not in registry.json()


def test_two_concurrent_lenders_produce_exactly_one_success(
    client: TestClient, tmp_path: Path
) -> None:
    pdf = make_pdf(tmp_path / "race.pdf")
    invoice = upload(client, "race.pdf", pdf, tmp_path, verified=True)
    assert accept_buyer_confirmation(client, invoice["id"])["status"] == "OFFERED"
    barrier = Barrier(2)

    def claim(lender: str) -> int:
        barrier.wait(timeout=5)
        response = client.post(
            f"/api/invoices/{invoice['id']}/finance", json={"lender_ref": lender}
        )
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(claim, ("Lender A", "Lender B")))

    assert sorted(statuses) == [200, 409]
    assert client.get(f"/api/invoices/{invoice['id']}").json()["status"] == "FINANCED"


def test_flagged_invoice_cannot_be_financed(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "flagged.pdf"
    lines = ["Supplier GSTIN: INVALID"] + [
        line for line in DOCUMENTS["invoice"] if not line.startswith("Supplier GSTIN:")
    ]
    generate_pdf(path, lines)
    invoice = upload(client, "flagged.pdf", path.read_bytes(), tmp_path)

    response = client.post(
        f"/api/invoices/{invoice['id']}/finance", json={"lender_ref": "Lender A"}
    )
    assert response.status_code == 409
    assert "eligible M4 offer" in response.json()["detail"]


def test_confirmation_link_is_single_use_and_acceptance_creates_offer(
    client: TestClient, tmp_path: Path
) -> None:
    invoice = upload(
        client, "accept.pdf", make_pdf(tmp_path / "accept.pdf"), tmp_path, verified=True
    )
    issued = client.post(f"/api/invoices/{invoice['id']}/confirmation-link")
    token = issued.json()["confirmation_path"].rsplit("/", 1)[-1]
    encoded, signature = token.split(".")
    altered_signature = ("A" if signature[0] != "A" else "B") + signature[1:]
    tampered = f"{encoded}.{altered_signature}"
    assert client.get(f"/api/confirm/{tampered}").status_code == 404
    response = client.post(f"/api/confirm/{token}", json={"decision": "accept"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "OFFERED"
    assert response.json()["offer"]["tier"] == "AUTO_OFFER"
    assert Decimal(response.json()["offer"]["advance_amount"]) == Decimal(
        invoice["amount"]
    ) * Decimal("0.90")
    assert client.post(f"/api/confirm/{token}", json={"decision": "accept"}).status_code == 409
    detail = client.get(f"/api/invoices/{invoice['id']}").json()
    assert detail["risk_assessment"]["source_label"] == "Simulated"
    assert Decimal(detail["offer"]["advance_amount"]) == Decimal(
        invoice["amount"]
    ) * Decimal("0.90")


def test_buyer_dispute_is_recorded_without_risk_or_offer(
    client: TestClient, tmp_path: Path
) -> None:
    invoice = upload(
        client, "dispute.pdf", make_pdf(tmp_path / "dispute.pdf"), tmp_path, verified=True
    )
    issued = client.post(f"/api/invoices/{invoice['id']}/confirmation-link")
    token = issued.json()["confirmation_path"].rsplit("/", 1)[-1]
    response = client.post(f"/api/confirm/{token}", json={"decision": "dispute"})
    assert response.status_code == 200
    assert response.json()["status"] == "DISPUTED"
    assert response.json()["risk_assessment"] is None
    assert response.json()["offer"] is None


def test_concurrent_buyer_submissions_consume_link_once(client: TestClient, tmp_path: Path) -> None:
    invoice = upload(
        client, "buyer-race.pdf", make_pdf(tmp_path / "buyer-race.pdf"), tmp_path, verified=True
    )
    issued = client.post(f"/api/invoices/{invoice['id']}/confirmation-link")
    token = issued.json()["confirmation_path"].rsplit("/", 1)[-1]
    barrier = Barrier(2)

    def decide(_: int) -> int:
        barrier.wait(timeout=5)
        return client.post(f"/api/confirm/{token}", json={"decision": "accept"}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(decide, (1, 2)))
    assert sorted(statuses) == [200, 409]
