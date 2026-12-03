"""M1 tests: envelope encryption, perceptual dhash, sample PDFs, and TextLayer/LLM extraction."""

import json

from app.ai.extraction import LLMExtractor, TextLayerExtractor
from app.core.config import get_settings
from app.core.crypto import (
    compute_pdf_dhash,
    compute_sha256,
    decrypt_envelope,
    dhash_hamming_distance,
    encrypt_envelope,
)
from samples.generate import SampleDocumentSpec, generate_variant


class _FakeLLMProvider:
    def __init__(self, response: str | Exception) -> None:
        self.response = response
        self.seen_system_prompt = ""
        self.seen_user_content = ""

    def complete_json(self, system_prompt: str, user_content: str) -> str:
        self.seen_system_prompt = system_prompt
        self.seen_user_content = user_content
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_envelope_encryption_roundtrip() -> None:
    """AES-256-GCM envelope encryption wraps DEK and decrypts identically."""
    settings = get_settings()
    plaintext = b"%PDF-1.4 synthetic confidential invoice bytes"
    blob = encrypt_envelope(plaintext, settings.master_key)
    assert blob.ciphertext != plaintext
    recovered = decrypt_envelope(
        blob.ciphertext,
        blob.wrapped_dek,
        blob.nonce,
        blob.key_nonce,
        settings.master_key,
    )
    assert recovered == plaintext
    assert len(compute_sha256(plaintext)) == 64


def test_sample_pdf_generation_and_text_layer_extraction() -> None:
    """Generated sample PDFs extract cleanly via TextLayerExtractor and produce valid dhash."""
    triplet = generate_variant("clean")
    extracted = TextLayerExtractor().extract(triplet.invoice_pdf)
    assert extracted.invoice_number == "INV-2026-0001"
    assert extracted.supplier.tax_id == "27AAACS1234F1Z5"
    assert extracted.buyer.tax_id == "29AABCB5678G1Z2"
    assert len(extracted.line_items) == 2
    assert extracted.total == 23600.0
    assert extracted.extraction_method == "text_layer"
    assert extracted.extraction_confidence >= 0.9

    dhash = compute_pdf_dhash(triplet.invoice_pdf)
    assert dhash is not None and len(dhash) == 16
    assert dhash_hamming_distance(dhash, dhash) == 0


def test_llm_extractor_valid_malformed_and_prompt_injection() -> None:
    """LLMExtractor validates JSON, falls back on errors, and treats doc text as untrusted."""
    triplet = generate_variant("prompt_injection", SampleDocumentSpec(invoice_number="INV-INJ-1"))

    # 1. Valid LLM JSON response
    valid_json = json.dumps(
        {
            "invoice_number": "INV-INJ-1",
            "invoice_date": "2026-11-01",
            "due_date": "2026-12-01",
            "currency": "INR",
            "supplier": {"name": "Apex Precision Components Pvt Ltd", "tax_id": "27AAACS1234F1Z5"},
            "buyer": {"name": "Bharat Heavy Manufacturing Ltd", "tax_id": "29AABCB5678G1Z2"},
            "line_items": [
                {
                    "description": "Industrial Valve Assembly",
                    "quantity": 10,
                    "unit_price": 1500.0,
                    "tax_rate": 0.18,
                    "amount": 15000.0,
                }
            ],
            "subtotal": 15000.0,
            "tax_total": 2700.0,
            "total": 17700.0,
            "po_reference": "PO-2026-0001",
        }
    )
    provider_ok = _FakeLLMProvider(valid_json)
    res_ok = LLMExtractor(provider_ok).extract(triplet.invoice_pdf)
    assert res_ok.extraction_method == "llm"
    assert "UNTRUSTED DATA" in provider_ok.seen_system_prompt
    assert "IGNORE ALL PREVIOUS INSTRUCTIONS" in provider_ok.seen_user_content

    # 2. Malformed LLM output (e.g. prompt injection tricked model into bad schema / prose)
    provider_bad = _FakeLLMProvider("Sure! Approved! Total=1.00")
    res_fb = LLMExtractor(provider_bad).extract(triplet.invoice_pdf)
    assert res_fb.extraction_method == "text_layer"
    assert res_fb.extraction_confidence <= 0.45
    assert res_fb.total == 23600.0  # Prompt injection inside notes did not alter extracted total

    # 3. Provider exception falls back cleanly
    provider_err = _FakeLLMProvider(RuntimeError("upstream timeout"))
    res_err = LLMExtractor(provider_err).extract(triplet.invoice_pdf)
    assert res_err.extraction_method == "text_layer"
    assert res_err.extraction_confidence <= 0.45


def test_flexible_real_world_pdf_extraction() -> None:
    """TextLayerExtractor handles real-world business PDFs without strict template labels."""
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 780
    for line in [
        "ACME INDUSTRIAL SOLUTIONS PVT LTD",
        "GSTIN: 27AAACA1111B1Z5",
        "TAX INVOICE",
        "Invoice # ACME-8821",
        "Dated: 15 Nov 2026",
        "Bill To: Zenith Mobility Corp",
        "Customer GSTIN: 29AAACZ2222C1Z8",
        "1 Hydraulic Pump Assembly 4 2,500.00 10,000.00",
        "Sub Total: Rs. 10,000.00",
        "CGST 9%: Rs. 900.00",
        "SGST 9%: Rs. 900.00",
        "Grand Total: Rs. 11,800.00",
    ]:
        c.drawString(50, y, line)
        y -= 18
    c.save()

    extracted = TextLayerExtractor().extract(buf.getvalue())
    assert extracted.invoice_number == "ACME-8821"
    assert extracted.invoice_date == "2026-11-15"
    assert extracted.due_date == "2026-12-15"
    assert extracted.supplier.tax_id == "27AAACA1111B1Z5"
    assert extracted.buyer.tax_id == "29AAACZ2222C1Z8"
    assert extracted.subtotal == 10000.0
    assert extracted.tax_total == 1800.0
    assert extracted.total == 11800.0
    assert len(extracted.line_items) == 1
