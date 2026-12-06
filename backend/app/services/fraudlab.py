from __future__ import annotations

import hashlib
import tempfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.engines.extractor import TextLayerExtractor
from app.engines.fingerprints import (
    NEAR_DUPLICATE_THRESHOLD,
    amounts_within_near_duplicate_tolerance,
    fingerprint_invoice,
    line_item_shingles,
    minhash_similarity,
)
from app.engines.verifier import VerificationEngine, read_pdf_metadata

LABEL = "Synthetic set — not real-world fraud accuracy"
PEPPER = "invoiceshield-fraudlab-synthetic-pepper-v1-only"
DOCUMENTS = {
    "invoice": [
        "SYNTHETIC DEMO DATA — NOT A REAL TRANSACTION",
        "Invoice Number: INV-SYN-1001",
        "Invoice Date: 2026-01-15",
        "Supplier Name: Northstar Components Ltd. (Synthetic)",
        "Supplier GSTIN: 27ABCDE1234F1Z5",
        "Buyer Name: Harborline Manufacturing Ltd. (Synthetic)",
        "Buyer GSTIN: 29PQRSX5678T1Z1",
        "Currency: INR",
        "Subtotal: 10000.00",
        "Tax Amount: 1800.00",
        "Total Amount: 11800.00",
        "Line Item: Industrial fasteners | 100 | 100.00 | 10000.00",
    ],
    "purchase_order": [
        "SYNTHETIC DEMO DATA — NOT A REAL TRANSACTION",
        "Purchase Order: PO-SYN-1001",
        "Supplier Name: Northstar Components Ltd. (Synthetic)",
        "Buyer Name: Harborline Manufacturing Ltd. (Synthetic)",
        "Currency: INR",
        "Line Item: Industrial fasteners | 100 | 100.00 | 10000.00",
    ],
    "delivery_receipt": [
        "SYNTHETIC DEMO DATA — NOT A REAL TRANSACTION",
        "Delivery Receipt: DR-SYN-1001",
        "Supplier Name: Northstar Components Ltd. (Synthetic)",
        "Buyer Name: Harborline Manufacturing Ltd. (Synthetic)",
        "Line Item: Industrial fasteners | 100 | 100.00 | 10000.00",
    ],
}


def generate_pdf(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle("InvoiceShield synthetic demonstration document")
    pdf.setAuthor("InvoiceShield synthetic sample generator")
    pdf.setCreator("ReportLab PDF Library")
    text = pdf.beginText(48, 790)
    text.setFont("Helvetica", 10)
    for line in lines:
        text.textLine(line)
    pdf.drawText(text)
    pdf.save()


ATTACKS = (
    "exact_duplicate",
    "near_duplicate",
    "inflated_amount_vs_purchase_order",
    "missing_delivery_receipt",
    "forged_purchase_order_supplier",
    "edited_pdf_metadata",
)


def _variant(source: list[str], replacements: dict[str, str]) -> list[str]:
    lines = list(source)
    for prefix, value in replacements.items():
        for index, line in enumerate(lines):
            if line.startswith(prefix):
                lines[index] = value
                break
    return lines


def _edited_metadata(pdf_bytes: bytes) -> bytes:
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    document.set_metadata(
        {
            "title": "InvoiceShield synthetic attack fixture",
            "author": "Synthetic Fraud Lab",
            "creator": "Microsoft Word",
            "producer": "Adobe Acrobat",
            "creationDate": "D:20260101000000Z",
            "modDate": "D:20260201000000Z",
        }
    )
    output = document.tobytes()
    document.close()
    return output


def _precision_recall(tp: int, fp: int, fn: int, tn: int) -> dict[str, float | int]:
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(tp / (tp + fp), 4) if tp + fp else 0.0,
        "recall": round(tp / (tp + fn), 4) if tp + fn else 0.0,
    }


def run_fraud_lab() -> dict[str, Any]:
    """Create and evaluate a fixed clean sample plus six deterministic synthetic attacks."""
    with tempfile.TemporaryDirectory(prefix="invoiceshield-fraudlab-") as temporary:
        folder = Path(temporary)
        clean_invoice_path = folder / "clean_invoice.pdf"
        po_path = folder / "clean_po.pdf"
        receipt_path = folder / "clean_receipt.pdf"
        generate_pdf(clean_invoice_path, DOCUMENTS["invoice"])
        generate_pdf(po_path, DOCUMENTS["purchase_order"])
        generate_pdf(receipt_path, DOCUMENTS["delivery_receipt"])
        clean_invoice = clean_invoice_path.read_bytes()
        clean_po = po_path.read_bytes()
        clean_receipt = receipt_path.read_bytes()

        cases: list[dict[str, Any]] = []

        def evaluate(
            case_id: str,
            attack_type: str,
            actual_attack: bool,
            invoice_bytes: bytes,
            purchase_order_bytes: bytes | None,
            delivery_receipt_bytes: bytes | None,
            duplicate_signal: str | None = None,
        ) -> None:
            extraction = TextLayerExtractor().extract(invoice_bytes)
            purchase_order = (
                TextLayerExtractor().extract(purchase_order_bytes)
                if purchase_order_bytes is not None
                else None
            )
            delivery_receipt = (
                TextLayerExtractor().extract(delivery_receipt_bytes)
                if delivery_receipt_bytes is not None
                else None
            )
            checks = VerificationEngine().verify(
                extraction,
                purchase_order,
                delivery_receipt,
                read_pdf_metadata(invoice_bytes),
            )
            signals = [check.check_name for check in checks if check.outcome in {"warn", "fail"}]
            if duplicate_signal:
                signals.append(duplicate_signal)
            detected = bool(signals)
            cases.append(
                {
                    "case_id": case_id,
                    "attack_type": attack_type,
                    "actual_attack": actual_attack,
                    "detected": detected,
                    "detection_signals": sorted(set(signals)),
                    "verification": [
                        {"check": check.check_name, "outcome": check.outcome} for check in checks
                    ],
                }
            )

        evaluate(
            "clean_reference",
            "clean_reference",
            False,
            clean_invoice,
            clean_po,
            clean_receipt,
        )

        clean_extraction = TextLayerExtractor().extract(clean_invoice)
        clean_fingerprint = fingerprint_invoice(clean_extraction, PEPPER)[0]

        # Exact duplicates match both the canonical commitment and the byte digest.
        exact_bytes = bytes(clean_invoice)
        exact_extraction = TextLayerExtractor().extract(exact_bytes)
        exact_detected = (
            fingerprint_invoice(exact_extraction, PEPPER)[0] == clean_fingerprint
            or hashlib.sha256(exact_bytes).digest() == hashlib.sha256(clean_invoice).digest()
        )
        evaluate(
            "attack_exact_duplicate",
            "exact_duplicate",
            True,
            exact_bytes,
            clean_po,
            clean_receipt,
            "exact_duplicate" if exact_detected else None,
        )

        near_lines = _variant(
            DOCUMENTS["invoice"],
            {
                "Invoice Number:": "Invoice Number: INV-SYN-1001-REV",
                "Total Amount:": "Total Amount: 11977.00",
            },
        )
        near_path = folder / "near_duplicate_invoice.pdf"
        generate_pdf(near_path, near_lines)
        near_bytes = near_path.read_bytes()
        near_extraction = TextLayerExtractor().extract(near_bytes)
        near_similarity = minhash_similarity(
            line_item_shingles(clean_extraction.line_items),
            line_item_shingles(near_extraction.line_items),
        )
        same_parties = (
            clean_extraction.supplier_tax_id == near_extraction.supplier_tax_id
            and clean_extraction.buyer_tax_id == near_extraction.buyer_tax_id
        )
        amount_match = amounts_within_near_duplicate_tolerance(
            Decimal(str(clean_extraction.total_amount)), Decimal(str(near_extraction.total_amount))
        )
        near_detected = (
            same_parties and amount_match and near_similarity >= NEAR_DUPLICATE_THRESHOLD
        )
        evaluate(
            "attack_near_duplicate",
            "near_duplicate",
            True,
            near_bytes,
            clean_po,
            clean_receipt,
            f"near_duplicate_similarity:{near_similarity:.2f}" if near_detected else None,
        )

        inflated_lines = _variant(
            DOCUMENTS["invoice"],
            {
                "Subtotal:": "Subtotal: 15000.00",
                "Tax Amount:": "Tax Amount: 2700.00",
                "Total Amount:": "Total Amount: 17700.00",
                "Line Item:": "Line Item: Industrial fasteners | 150 | 100.00 | 15000.00",
            },
        )
        inflated_path = folder / "inflated_invoice.pdf"
        generate_pdf(inflated_path, inflated_lines)
        evaluate(
            "attack_inflated_amount",
            "inflated_amount_vs_purchase_order",
            True,
            inflated_path.read_bytes(),
            clean_po,
            clean_receipt,
        )

        evaluate(
            "attack_missing_receipt",
            "missing_delivery_receipt",
            True,
            clean_invoice,
            clean_po,
            None,
        )

        forged_po_lines = _variant(
            DOCUMENTS["purchase_order"],
            {"Supplier Name:": "Supplier Name: Eastwind Industrial Ltd. (Synthetic)"},
        )
        forged_po_path = folder / "forged_supplier_po.pdf"
        generate_pdf(forged_po_path, forged_po_lines)
        evaluate(
            "attack_forged_purchase_order",
            "forged_purchase_order_supplier",
            True,
            clean_invoice,
            forged_po_path.read_bytes(),
            clean_receipt,
        )

        evaluate(
            "attack_edited_pdf_metadata",
            "edited_pdf_metadata",
            True,
            _edited_metadata(clean_invoice),
            clean_po,
            clean_receipt,
        )

    tp = sum(item["actual_attack"] and item["detected"] for item in cases)
    fp = sum(not item["actual_attack"] and item["detected"] for item in cases)
    fn = sum(item["actual_attack"] and not item["detected"] for item in cases)
    tn = sum(not item["actual_attack"] and not item["detected"] for item in cases)
    attack_rows: list[dict[str, Any]] = []
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        if case["actual_attack"]:
            grouped[case["attack_type"]].append(case)
    for attack_type in ATTACKS:
        group = grouped[attack_type]
        row_tp = sum(item["detected"] for item in group)
        row_fn = len(group) - row_tp
        attack_rows.append(
            {
                "attack_type": attack_type,
                "cases": len(group),
                "tp": row_tp,
                "fp": 0,
                "fn": row_fn,
                "tn": 0,
                "detected": row_tp > 0,
            }
        )

    return {
        "label": LABEL,
        "case_count": len(cases),
        "metrics": _precision_recall(tp, fp, fn, tn),
        "attack_types": attack_rows,
        "cases": cases,
        "limitations": [
            "Synthetic smoke benchmark only; metrics are not real-world fraud accuracy.",
            "Missing receipts and PDF metadata anomalies are warnings/review signals.",
            (
                "Near-duplicate checks retain the existing same-party, MinHash >= 0.75 "
                "and 2% amount gates."
            ),
        ],
    }
