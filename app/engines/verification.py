"""Deterministic invoice verification engine (three-way match, math, GSTIN, forensics, dates)."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from pypdf import PdfReader

from app.ai.extraction import SupportDocumentData
from app.schemas.invoice import CanonicalInvoice, VerificationOutcome, VerificationSeverity

_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
_SUSPICIOUS_PRODUCER_TOKENS = (
    "photoshop",
    "gimp",
    "canva",
    "illustrator",
    "tamper",
    "ilovepdf",
    "sejda",
    "phantom",
    "acrobat pro",
)


@dataclass(frozen=True)
class CheckResult:
    """Pure result produced by a verification rule."""

    check_name: str
    outcome: VerificationOutcome
    severity: VerificationSeverity
    weight: float
    evidence: dict[str, Any]
    simulated: bool = False


def _within_tolerance(actual: float, expected: float, tolerance_pct: float) -> bool:
    if abs(actual - expected) <= 0.02:
        return True
    denom = max(abs(expected), 1e-6)
    return abs(actual - expected) / denom <= tolerance_pct


def _norm_id(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]", "", value.lower())


def check_three_way_match_po(
    invoice: CanonicalInvoice,
    po_data: SupportDocumentData | None,
    tolerance_pct: float = 0.01,
) -> CheckResult:
    """Verify invoice against Purchase Order (party IDs, PO ref, line items, totals)."""
    if po_data is None:
        return CheckResult(
            check_name="three_way_match_po",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.NORMAL,
            weight=0.25,
            evidence={"reason": "Purchase Order PDF was not supplied", "simulated_erp": True},
            simulated=True,
        )

    issues: list[str] = []
    if po_data.supplier and _norm_id(po_data.supplier.tax_id) != _norm_id(invoice.supplier.tax_id):
        issues.append(
            f"Supplier GSTIN mismatch: invoice={invoice.supplier.tax_id}, "
            f"po={po_data.supplier.tax_id}"
        )
    if po_data.buyer and _norm_id(po_data.buyer.tax_id) != _norm_id(invoice.buyer.tax_id):
        issues.append(
            f"Buyer GSTIN mismatch: invoice={invoice.buyer.tax_id}, po={po_data.buyer.tax_id}"
        )
    if (
        invoice.po_reference
        and po_data.po_reference
        and _norm_id(invoice.po_reference) != _norm_id(po_data.po_reference)
    ):
        issues.append(
            f"PO reference mismatch: invoice={invoice.po_reference}, po={po_data.po_reference}"
        )

    if po_data.total is not None and not _within_tolerance(
        invoice.total, po_data.total, tolerance_pct
    ):
        issues.append(
            f"Total exceeds tolerance ({tolerance_pct*100:.1f}%): "
            f"invoice={invoice.total:.2f}, po={po_data.total:.2f}"
        )

    if len(po_data.line_items) != len(invoice.line_items):
        issues.append(
            f"Line item count mismatch: invoice={len(invoice.line_items)}, "
            f"po={len(po_data.line_items)}"
        )
    else:
        for idx, (inv_item, po_item) in enumerate(
            zip(invoice.line_items, po_data.line_items, strict=True), start=1
        ):
            if inv_item.quantity > po_item.quantity * (1.0 + tolerance_pct) + 1e-6:
                issues.append(
                    f"Line {idx} quantity exceeds PO: invoice={inv_item.quantity}, "
                    f"po={po_item.quantity}"
                )
            if not _within_tolerance(inv_item.unit_price, po_item.unit_price, tolerance_pct):
                issues.append(
                    f"Line {idx} unit_price exceeds tolerance: "
                    f"invoice={inv_item.unit_price:.2f}, po={po_item.unit_price:.2f}"
                )

    if issues:
        return CheckResult(
            check_name="three_way_match_po",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.25,
            evidence={"issues": issues, "tolerance_pct": tolerance_pct, "simulated_erp": True},
            simulated=True,
        )

    return CheckResult(
        check_name="three_way_match_po",
        outcome=VerificationOutcome.PASS,
        severity=VerificationSeverity.NORMAL,
        weight=0.25,
        evidence={
            "po_reference": po_data.po_reference,
            "po_total": po_data.total,
            "invoice_total": invoice.total,
            "tolerance_pct": tolerance_pct,
            "simulated_erp": True,
        },
        simulated=True,
    )


def check_three_way_match_delivery(
    invoice: CanonicalInvoice,
    dr_data: SupportDocumentData | None,
    tolerance_pct: float = 0.01,
) -> CheckResult:
    """Verify invoice against Delivery Receipt (presence, parties, delivered quantities)."""
    if dr_data is None:
        return CheckResult(
            check_name="three_way_match_delivery",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.20,
            evidence={"reason": "Missing Delivery Receipt", "simulated_erp": True},
            simulated=True,
        )

    issues: list[str] = []
    if dr_data.supplier and _norm_id(dr_data.supplier.tax_id) != _norm_id(invoice.supplier.tax_id):
        issues.append("Delivery receipt supplier GSTIN does not match invoice")
    if dr_data.buyer and _norm_id(dr_data.buyer.tax_id) != _norm_id(invoice.buyer.tax_id):
        issues.append("Delivery receipt buyer GSTIN does not match invoice")
    if (
        invoice.po_reference
        and dr_data.po_reference
        and _norm_id(invoice.po_reference) != _norm_id(dr_data.po_reference)
    ):
        issues.append("Delivery receipt PO reference does not match invoice")

    inv_total_qty = sum(item.quantity for item in invoice.line_items)
    dr_total_qty = (
        dr_data.total_delivered_qty
        if dr_data.total_delivered_qty is not None
        else sum(item.quantity for item in dr_data.line_items)
    )
    if dr_total_qty + 1e-6 < inv_total_qty * (1.0 - tolerance_pct):
        issues.append(
            f"Delivered quantity ({dr_total_qty}) is less than invoiced quantity ({inv_total_qty})"
        )

    if issues:
        return CheckResult(
            check_name="three_way_match_delivery",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.20,
            evidence={"issues": issues, "simulated_erp": True},
            simulated=True,
        )

    return CheckResult(
        check_name="three_way_match_delivery",
        outcome=VerificationOutcome.PASS,
        severity=VerificationSeverity.NORMAL,
        weight=0.20,
        evidence={
            "delivery_receipt_no": dr_data.reference_number,
            "delivered_qty": dr_total_qty,
            "invoiced_qty": inv_total_qty,
            "simulated_erp": True,
        },
        simulated=True,
    )


def check_arithmetic_and_tax(
    invoice: CanonicalInvoice,
    tolerance_pct: float = 0.01,
) -> CheckResult:
    """Validate line item amounts, subtotal, tax total, and grand total."""
    issues: list[str] = []
    computed_subtotal = 0.0
    computed_tax = 0.0

    for idx, item in enumerate(invoice.line_items, start=1):
        expected_amt = round(item.quantity * item.unit_price, 2)
        if not _within_tolerance(item.amount, expected_amt, tolerance_pct):
            issues.append(
                f"Line {idx} amount={item.amount:.2f} != qty*unit_price={expected_amt:.2f}"
            )
        computed_subtotal += item.amount
        computed_tax += item.amount * item.tax_rate

    computed_subtotal = round(computed_subtotal, 2)
    computed_tax = round(computed_tax, 2)
    computed_total = round(invoice.subtotal + invoice.tax_total, 2)

    if not _within_tolerance(invoice.subtotal, computed_subtotal, tolerance_pct):
        issues.append(f"Subtotal={invoice.subtotal:.2f} != line sum={computed_subtotal:.2f}")
    if not _within_tolerance(invoice.tax_total, computed_tax, tolerance_pct):
        issues.append(f"Tax total={invoice.tax_total:.2f} != computed tax={computed_tax:.2f}")
    if not _within_tolerance(invoice.total, computed_total, tolerance_pct):
        issues.append(f"Total={invoice.total:.2f} != subtotal+tax={computed_total:.2f}")

    if issues:
        return CheckResult(
            check_name="arithmetic_and_tax",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.20,
            evidence={"issues": issues},
        )

    return CheckResult(
        check_name="arithmetic_and_tax",
        outcome=VerificationOutcome.PASS,
        severity=VerificationSeverity.NORMAL,
        weight=0.20,
        evidence={
            "computed_subtotal": computed_subtotal,
            "computed_tax": computed_tax,
            "computed_total": computed_total,
        },
    )


def _mock_gstin_lookup(gstin: str) -> dict[str, Any]:
    """Simulated GSTIN registry lookup (format already checked separately)."""
    normalized = gstin.strip().upper()
    if not _GSTIN_RE.match(normalized):
        return {"gstin": normalized, "status": "INVALID_FORMAT", "simulated": True}
    if "ZZZZZ" in normalized or "9999Z" in normalized:
        return {"gstin": normalized, "status": "NOT_FOUND_IN_REGISTRY", "simulated": True}
    return {
        "gstin": normalized,
        "status": "ACTIVE",
        "state_code": normalized[:2],
        "simulated": True,
    }


def _mock_irn_lookup(invoice: CanonicalInvoice) -> dict[str, Any]:
    """Simulated Indian e-Invoice IRN (64-hex SHA-256) IRP verification."""
    preimage = (
        f"{invoice.supplier.tax_id.strip().upper()}|"
        f"{invoice.invoice_number.strip().upper()}|{invoice.invoice_date}"
    )
    irn = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    return {
        "irn": irn,
        "irn_format_valid": len(irn) == 64,
        "irp_status": "REGISTERED_SIMULATED",
        "simulated": True,
    }


def check_gstin_and_lookup(invoice: CanonicalInvoice) -> CheckResult:
    """Validate GSTIN regex format and query simulated GSTIN & e-Invoice IRN registries."""
    sup_gstin = invoice.supplier.tax_id.strip().upper()
    buy_gstin = invoice.buyer.tax_id.strip().upper()

    sup_lookup = _mock_gstin_lookup(sup_gstin)
    buy_lookup = _mock_gstin_lookup(buy_gstin)
    irn_lookup = _mock_irn_lookup(invoice)

    issues: list[str] = []
    if sup_lookup["status"] != "ACTIVE":
        issues.append(f"Supplier GSTIN invalid or inactive: {sup_gstin} ({sup_lookup['status']})")
    if buy_lookup["status"] != "ACTIVE":
        issues.append(f"Buyer GSTIN invalid or inactive: {buy_gstin} ({buy_lookup['status']})")

    if issues:
        return CheckResult(
            check_name="gstin_validation",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.15,
            evidence={
                "issues": issues,
                "supplier_lookup": sup_lookup,
                "buyer_lookup": buy_lookup,
                "irn_lookup": irn_lookup,
                "simulated": True,
            },
            simulated=True,
        )

    return CheckResult(
        check_name="gstin_validation",
        outcome=VerificationOutcome.PASS,
        severity=VerificationSeverity.NORMAL,
        weight=0.15,
        evidence={
            "supplier_lookup": sup_lookup,
            "buyer_lookup": buy_lookup,
            "irn_lookup": irn_lookup,
            "simulated": True,
        },
        simulated=True,
    )


def _parse_pdf_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned.startswith("D:"):
        cleaned = cleaned[2:]
    digits = "".join(ch for ch in cleaned[:14] if ch.isdigit())
    if len(digits) < 8:
        return None
    padded = digits.ljust(14, "0")
    try:
        return datetime.strptime(padded[:14], "%Y%m%d%H%M%S")
    except ValueError:
        return None


def check_pdf_forensics(invoice_pdf_bytes: bytes) -> CheckResult:
    """Inspect PDF metadata for post-creation tampering, producer mismatches, and editors."""
    try:
        reader = PdfReader(io.BytesIO(invoice_pdf_bytes))
        meta = {str(k): str(v) for k, v in (reader.metadata or {}).items() if v is not None}
    except Exception as exc:
        return CheckResult(
            check_name="pdf_forensics",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.10,
            evidence={"error": f"Failed to inspect PDF metadata: {exc}"},
        )

    creator = meta.get("/Creator", "")
    producer = meta.get("/Producer", "")
    creation_raw = meta.get("/CreationDate")
    mod_raw = meta.get("/ModDate")

    creation_dt = _parse_pdf_date(creation_raw)
    mod_dt = _parse_pdf_date(mod_raw)

    issues: list[str] = []
    if creation_dt and mod_dt and (mod_dt - creation_dt).total_seconds() > 60:
        issues.append(f"PDF ModDate ({mod_raw}) is after CreationDate ({creation_raw})")

    combined_tools = f"{creator} {producer}".lower()
    for token in _SUSPICIOUS_PRODUCER_TOKENS:
        if token in combined_tools:
            issues.append(f"Suspicious PDF editing tool detected: '{token}'")

    if (
        creator
        and producer
        and "word" in creator.lower()
        and "reportlab" not in producer.lower()
        and ("adobe" in producer.lower() or "photoshop" in producer.lower())
    ):
        issues.append(
            f"Creator/Producer mismatch: creator='{creator}', producer='{producer}'"
        )

    if issues:
        return CheckResult(
            check_name="pdf_forensics",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.10,
            evidence={
                "issues": issues,
                "creator": creator,
                "producer": producer,
                "creation_date": creation_raw,
                "mod_date": mod_raw,
            },
        )

    return CheckResult(
        check_name="pdf_forensics",
        outcome=VerificationOutcome.PASS,
        severity=VerificationSeverity.NORMAL,
        weight=0.10,
        evidence={
            "creator": creator,
            "producer": producer,
            "creation_date": creation_raw,
            "mod_date": mod_raw,
        },
    )


def check_date_logic(
    invoice: CanonicalInvoice,
    po_data: SupportDocumentData | None,
    dr_data: SupportDocumentData | None,
) -> CheckResult:
    """Verify chronological consistency across PO, delivery, invoice, and due dates."""
    issues: list[str] = []
    try:
        inv_date = date.fromisoformat(invoice.invoice_date)
        due_date = date.fromisoformat(invoice.due_date)
    except ValueError as exc:
        return CheckResult(
            check_name="date_logic",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.10,
            evidence={"issues": [f"Invalid ISO date format: {exc}"]},
        )

    if due_date <= inv_date:
        issues.append(f"Due date ({due_date}) must be after invoice date ({inv_date})")

    if dr_data and dr_data.doc_date:
        try:
            del_date = date.fromisoformat(dr_data.doc_date)
            if inv_date < del_date:
                issues.append(
                    f"Invoice date ({inv_date}) precedes delivery date ({del_date})"
                )
        except ValueError:
            issues.append(f"Unparseable delivery date: {dr_data.doc_date}")

    if po_data and po_data.doc_date:
        try:
            po_date = date.fromisoformat(po_data.doc_date)
            if inv_date < po_date:
                issues.append(f"Invoice date ({inv_date}) precedes PO date ({po_date})")
        except ValueError:
            issues.append(f"Unparseable PO date: {po_data.doc_date}")

    if issues:
        return CheckResult(
            check_name="date_logic",
            outcome=VerificationOutcome.FAIL,
            severity=VerificationSeverity.CRITICAL,
            weight=0.10,
            evidence={"issues": issues},
        )

    return CheckResult(
        check_name="date_logic",
        outcome=VerificationOutcome.PASS,
        severity=VerificationSeverity.NORMAL,
        weight=0.10,
        evidence={
            "invoice_date": invoice.invoice_date,
            "due_date": invoice.due_date,
            "po_date": po_data.doc_date if po_data else None,
            "delivery_date": dr_data.doc_date if dr_data else None,
        },
    )


def run_all_verification_checks(
    *,
    invoice: CanonicalInvoice,
    invoice_pdf_bytes: bytes,
    po_data: SupportDocumentData | None = None,
    dr_data: SupportDocumentData | None = None,
    tolerance_pct: float = 0.01,
) -> list[CheckResult]:
    """Run all deterministic verification checks and return ordered results."""
    return [
        check_three_way_match_po(invoice, po_data, tolerance_pct=tolerance_pct),
        check_three_way_match_delivery(invoice, dr_data, tolerance_pct=tolerance_pct),
        check_arithmetic_and_tax(invoice, tolerance_pct=tolerance_pct),
        check_gstin_and_lookup(invoice),
        check_pdf_forensics(invoice_pdf_bytes),
        check_date_logic(invoice, po_data, dr_data),
    ]
