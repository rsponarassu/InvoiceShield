import base64
from collections.abc import Generator
from io import BytesIO
from pathlib import Path

import fitz
import pytesseract
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings
from app.core.database import get_engine
from app.engines.extractor import TextLayerExtractor
from app.engines.pdf_text import PDFTextReader
from app.main import app
from app.services.encrypted_storage import LocalEncryptedStorage
from scripts.generate_samples import DOCUMENTS, generate_pdf


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "encrypted"))
    monkeypatch.setenv("INVOICESHIELD_WRAPPING_KEY_BASE64", base64.b64encode(b"k" * 32).decode())
    monkeypatch.setenv("INVOICESHIELD_FINGERPRINT_PEPPER", "p" * 64)
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        get_engine.cache_clear()
        get_settings.cache_clear()


def synthetic_invoice(tmp_path: Path) -> bytes:
    sample_path = tmp_path / "invoice_synthetic.pdf"
    generate_pdf(sample_path, DOCUMENTS["invoice"])
    return sample_path.read_bytes()


def scanned_invoice_pdf() -> bytes:
    image = Image.new("RGB", (1800, 600), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 56)
    draw.text((60, 100), "Invoice Number: INV-SCAN-001", fill="black", font=font)
    draw.text((60, 240), "Total Amount: 118.00", fill="black", font=font)
    png = BytesIO()
    image.save(png, format="PNG")
    pdf = fitz.open()
    page = pdf.new_page(width=600, height=200)
    page.insert_image(page.rect, stream=png.getvalue())
    payload = pdf.tobytes()
    pdf.close()
    return payload


def localized_scanned_invoice_pdf(text: str, font_path: str) -> bytes:
    image = Image.new("RGB", (2400, 700), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_path, 72)
    draw.multiline_text((60, 100), text, fill="black", font=font, spacing=70)
    png = BytesIO()
    image.save(png, format="PNG")
    pdf = fitz.open()
    page = pdf.new_page(width=800, height=234)
    page.insert_image(page.rect, stream=png.getvalue())
    payload = pdf.tobytes()
    pdf.close()
    return payload


def test_scanned_invoice_upload_uses_ocr_end_to_end(client: TestClient) -> None:
    try:
        pytesseract.get_tesseract_version()
    except pytesseract.TesseractNotFoundError:
        pytest.skip("Native Tesseract OCR is not installed in this environment.")

    response = client.post(
        "/api/invoices",
        files={"invoice": ("scanned-invoice.pdf", scanned_invoice_pdf(), "application/pdf")},
    )

    assert response.status_code == 201, response.text
    record = response.json()
    assert record["invoice_number"] == "INV-SCAN-001"
    assert record["amount"] == "118.00"
    assert record["extraction_confidence"] == "low"
    assert record["status"] == "SUBMITTED"


@pytest.mark.parametrize(
    ("language", "text", "font_path", "script_marker", "invoice_number"),
    [
        (
            "hindi",
            "चालान संख्या: 1001\nकुल राशि: INR 118.00",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
            "चालान",
            "1001",
        ),
        (
            "tamil",
            "விலைப்பட்டியல் எண்: 2002\nமொத்த தொகை: INR 118.00",
            "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf",
            "விலைப்பட்டியல்",
            "2002",
        ),
    ],
)
def test_hindi_and_tamil_scanned_invoice_uploads(
    client: TestClient,
    language: str,
    text: str,
    font_path: str,
    script_marker: str,
    invoice_number: str,
) -> None:
    try:
        pytesseract.get_tesseract_version()
    except pytesseract.TesseractNotFoundError:
        pytest.skip("Native Tesseract OCR is not installed in this environment.")
    if not Path(font_path).exists():
        pytest.skip(f"A synthetic {language} font is not installed in this environment.")

    pdf_bytes = localized_scanned_invoice_pdf(text, font_path)
    extracted = PDFTextReader().extract(pdf_bytes)
    assert extracted.pages[0].method == "ocr"
    assert script_marker in extracted.text

    response = client.post(
        "/api/invoices",
        files={"invoice": (f"{language}-invoice.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["extraction"]["extractor"] == "ocr"
    assert record["extraction_confidence"] == "low"
    assert record["status"] == "SUBMITTED"
    assert record["invoice_number"] == invoice_number
    assert record["amount"] == "118.00"


@pytest.mark.parametrize(
    ("text", "invoice_number", "supplier", "buyer"),
    [
        (
            "चालान संख्या: 1001\nचालान तिथि: 01/12/2026\n"
            "आपूर्तिकर्ता का नाम: दक्षिण ट्रेडर्स\nआपूर्तिकर्ता GSTIN: 29ABCDE1234F1Z5\n"
            "खरीदार का नाम: चेन्नई उद्योग\nखरीदार GSTIN: 33ABCDE1234F1Z5\n"
            "मुद्रा: INR\nउप-योग: 100.00\nकर राशि: 18.00\nकुल राशि: 118.00",
            "1001",
            "दक्षिण ट्रेडर्स",
            "चेन्नई उद्योग",
        ),
        (
            "விலைப்பட்டியல் எண்: 2002\nவிலைப்பட்டியல் தேதி: 01/12/2026\n"
            "வழங்குநர் பெயர்: தெற்கு வர்த்தகம்\nவழங்குநர் GSTIN: 29ABCDE1234F1Z5\n"
            "வாங்குபவர் பெயர்: சென்னை தொழில்\nவாங்குபவர் GSTIN: 33ABCDE1234F1Z5\n"
            "நாணயம்: INR\nதுணைத்தொகை: 100.00\nவரி தொகை: 18.00\nமொத்த தொகை: 118.00",
            "2002",
            "தெற்கு வர்த்தகம்",
            "சென்னை தொழில்",
        ),
    ],
)
def test_hindi_and_tamil_labels_extract_invoice_fields(
    text: str, invoice_number: str, supplier: str, buyer: str
) -> None:
    extracted = TextLayerExtractor().extract(b"synthetic", text_override=text)

    assert extracted.invoice_number == invoice_number
    assert extracted.invoice_date is not None
    assert extracted.invoice_date.isoformat() == "2026-12-01"
    assert extracted.supplier_name == supplier
    assert extracted.supplier_tax_id == "29ABCDE1234F1Z5"
    assert extracted.buyer_name == buyer
    assert extracted.buyer_tax_id == "33ABCDE1234F1Z5"
    assert extracted.currency == "INR"
    assert str(extracted.subtotal) == "100.00"
    assert str(extracted.tax_amount) == "18.00"
    assert str(extracted.total_amount) == "118.00"


@pytest.mark.parametrize("prefix", ["INR", "000", "OOO", "[111"])
def test_total_parser_accepts_bounded_ocr_currency_prefixes(prefix: str) -> None:
    extracted = TextLayerExtractor().extract(
        b"synthetic",
        text_override=f"चालान संख्या: 1001\nकुल राशि: {prefix} 118.00",
    )

    assert extracted.invoice_number == "1001"
    assert str(extracted.total_amount) == "118.00"


def test_text_layer_extractor_reads_synthetic_invoice(tmp_path: Path) -> None:
    extraction = TextLayerExtractor().extract(synthetic_invoice(tmp_path))

    assert extraction.invoice_number == "INV-SYN-1001"
    assert extraction.invoice_date is not None
    assert extraction.supplier_name == "Northstar Components Ltd. (Synthetic)"
    assert str(extraction.total_amount) == "11800.00"
    assert len(extraction.line_items) == 1
    assert extraction.confidence == "high"


def test_incomplete_extraction_is_low_confidence(tmp_path: Path) -> None:
    path = tmp_path / "incomplete.pdf"
    generate_pdf(path, ["SYNTHETIC DEMO DATA", "Currency: INR"])

    extraction = TextLayerExtractor().extract(path.read_bytes())

    assert extraction.confidence == "low"
    assert "invoice_number" in extraction.missing_fields
    assert extraction.total_amount is None


def test_envelope_encryption_round_trips_and_hides_plaintext(tmp_path: Path) -> None:
    plain = b"%PDF-1.4 synthetic private document bytes"
    storage = LocalEncryptedStorage(tmp_path, base64.b64encode(b"w" * 32).decode())

    stored = storage.encrypt_and_store("doc-test", plain)
    encrypted_bytes = (tmp_path / stored.relative_path).read_bytes()

    assert plain not in encrypted_bytes
    assert encrypted_bytes.startswith(b"ISD1")
    assert (
        storage.decrypt("doc-test", stored.relative_path, stored.wrapped_key, stored.wrap_nonce)
        == plain
    )


def test_invoice_upload_persists_encrypted_documents_and_extraction(
    client: TestClient, tmp_path: Path
) -> None:
    invoice_pdf = synthetic_invoice(tmp_path)
    po_path = tmp_path / "purchase_order.pdf"
    receipt_path = tmp_path / "delivery_receipt.pdf"
    generate_pdf(po_path, DOCUMENTS["purchase_order"])
    generate_pdf(receipt_path, DOCUMENTS["delivery_receipt"])

    response = client.post(
        "/api/invoices",
        files={
            "invoice": ("invoice.pdf", invoice_pdf, "application/pdf"),
            "purchase_order": ("po.pdf", po_path.read_bytes(), "application/pdf"),
            "delivery_receipt": ("receipt.pdf", receipt_path.read_bytes(), "application/pdf"),
        },
    )

    assert response.status_code == 201, response.text
    invoice = response.json()
    assert invoice["invoice_number"] == "INV-SYN-1001"
    assert invoice["status"] == "VERIFIED"
    assert invoice["extraction_confidence"] == "high"
    assert len(invoice["verification_results"]) == 5
    assert all(result["outcome"] == "pass" for result in invoice["verification_results"])
    assert len(invoice["documents"]) == 3
    assert all(document["encrypted"] for document in invoice["documents"])
    assert all("wrapped_key" not in document for document in invoice["documents"])
    invoice_document = next(
        document for document in invoice["documents"] if document["type"] == "invoice"
    )
    assert invoice["deduplication"]["file_sha256"] == invoice_document["sha256"]
    assert len(invoice["deduplication"]["perceptual_hash"]) == 16
    assert "commitment" not in invoice["deduplication"]
    assert invoice["line_items"][0]["description"] == "Industrial fasteners"

    local_storage = tmp_path / "encrypted"
    for document in invoice["documents"]:
        payload = (local_storage / f"{document['id']}.enc").read_bytes()
        assert b"INV-SYN-1001" not in payload

    list_response = client.get("/api/invoices")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1
    detail_response = client.get(f"/api/invoices/{invoice['id']}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert len(detail["documents"]) == 3
    assert detail["verification_results"] == invoice["verification_results"]


def test_upload_flags_invalid_gstin_with_persisted_evidence(
    client: TestClient, tmp_path: Path
) -> None:
    invalid_lines = [
        "Supplier GSTIN: INVALID",
        *[line for line in DOCUMENTS["invoice"] if not line.startswith("Supplier GSTIN:")],
    ]
    invalid_pdf = tmp_path / "invoice_invalid_gstin.pdf"
    generate_pdf(invalid_pdf, invalid_lines)

    response = client.post(
        "/api/invoices",
        files={
            "invoice": ("invoice_invalid_gstin.pdf", invalid_pdf.read_bytes(), "application/pdf")
        },
    )

    assert response.status_code == 201, response.text
    invoice = response.json()
    assert invoice["status"] == "FLAGGED"
    gstin_check = next(
        item
        for item in invoice["verification_results"]
        if item["check_name"] == "gstin_format_mock_lookup"
    )
    assert gstin_check["outcome"] == "fail"
    assert "structural format" in gstin_check["evidence"]["summary"]
    assert client.get(f"/api/invoices/{invoice['id']}").json()["status"] == "FLAGGED"


def test_upload_rejects_non_pdf_before_creating_invoice(client: TestClient) -> None:
    response = client.post(
        "/api/invoices",
        files={"invoice": ("invoice.pdf", b"not a pdf", "application/pdf")},
    )

    assert response.status_code == 415
    assert client.get("/api/invoices").json() == []


def test_invoice_events_anchor_proof_and_tamper(client: TestClient, tmp_path: Path) -> None:
    pdf = synthetic_invoice(tmp_path)
    created = client.post(
        "/api/invoices", files={"invoice": ("synthetic.pdf", pdf, "application/pdf")}
    )
    assert created.status_code == 201, created.text
    invoice_id = created.json()["id"]
    response = client.get("/api/audit/events", params={"invoice_id": invoice_id})
    assert response.status_code == 200
    events = response.json()
    assert events and events[0]["event_type"] == "invoice.created"
    assert events[0]["prev_hash"] is None
    assert len(events) >= 1
    anchored = client.post("/api/audit/anchor")
    assert anchored.status_code == 200 and anchored.json()["anchored"]
    proof = client.get(f"/api/audit/proof/{events[0]['id']}")
    assert proof.status_code == 200 and proof.json()["valid"]
    assert client.post("/api/audit/verify", json={}).json()["valid"]
    tampered = client.post("/api/audit/tamper-test", params={"event_id": events[0]["id"]})
    assert tampered.status_code == 200
    assert tampered.json()["verification"]["valid"] is False
