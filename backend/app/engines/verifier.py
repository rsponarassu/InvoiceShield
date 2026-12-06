import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.engines.extraction_schema import ExtractedLineItem, InvoiceExtraction

Outcome = Literal["pass", "warn", "fail"]
_CHECK_WEIGHT = 20
_GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_PDF_DATE_PATTERN = re.compile(
    r"^(?:D:)?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?(Z|[+-]\d{2}'?\d{2}'?)?$"
)


class CheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check_name: str = Field(min_length=1, max_length=80)
    outcome: Outcome
    weight: int = Field(ge=0, le=100)
    evidence: dict[str, Any]


class GSTINLookup(Protocol):
    def lookup(self, gstin: str) -> str | None: ...


class SyntheticGSTINLookup:
    """Offline fixture lookup; this is simulated data, not an authority registry."""

    _records = {
        "27ABCDE1234F1Z5": "Northstar Components Ltd. (Synthetic)",
        "29PQRSX5678T1Z1": "Harborline Manufacturing Ltd. (Synthetic)",
    }

    def lookup(self, gstin: str) -> str | None:
        return self._records.get(gstin.upper())


def _normalized(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _check(
    check_name: str,
    *,
    failures: list[str],
    warnings: list[str],
    details: list[dict[str, Any]],
    notes: list[str] | None = None,
) -> CheckResult:
    outcome: Outcome = "fail" if failures else "warn" if warnings else "pass"
    return CheckResult(
        check_name=check_name,
        outcome=outcome,
        weight=_CHECK_WEIGHT,
        evidence={
            "summary": (
                "; ".join(failures)
                if failures
                else "; ".join(warnings)
                if warnings
                else "All compared values are consistent."
            ),
            "failures": failures,
            "warnings": warnings,
            "comparisons": details,
            "notes": notes or [],
        },
    )


def _line_map(document: InvoiceExtraction) -> dict[str, list[ExtractedLineItem]]:
    result: dict[str, list[ExtractedLineItem]] = {}
    for item in document.line_items:
        result.setdefault(_normalized(item.description), []).append(item)
    return result


def _compare_decimal(
    check: str,
    label: str,
    expected: Decimal,
    actual: Decimal,
    tolerance: Decimal,
    details: list[dict[str, Any]],
    failures: list[str],
) -> None:
    difference = abs(expected - actual)
    passed = difference <= tolerance
    details.append(
        {
            "comparison": label,
            "expected": str(expected),
            "actual": str(actual),
            "difference": str(difference),
            "tolerance": str(tolerance),
            "outcome": "pass" if passed else "fail",
        }
    )
    if not passed:
        failures.append(f"{check}: {label} differs by {difference} (tolerance {tolerance}).")


def _three_way_match(
    invoice: InvoiceExtraction,
    purchase_order: InvoiceExtraction | None,
    delivery_receipt: InvoiceExtraction | None,
    tolerance: Decimal,
) -> CheckResult:
    failures: list[str] = []
    warnings: list[str] = []
    details: list[dict[str, object]] = []
    supporting = (("purchase_order", purchase_order), ("delivery_receipt", delivery_receipt))

    for document_name, document in supporting:
        if document is None:
            warnings.append(f"{document_name.replace('_', ' ').title()} was not provided.")
            continue
        for field_name in ("supplier_name", "buyer_name"):
            base = getattr(invoice, field_name)
            counterpart = getattr(document, field_name)
            if not base or not counterpart:
                warnings.append(
                    f"{document_name}: {field_name.replace('_', ' ')} is not available "
                    "in both documents."
                )
                continue
            matched = _normalized(base) == _normalized(counterpart)
            details.append(
                {
                    "comparison": f"{document_name}.{field_name}",
                    "invoice": base,
                    "supporting_document": counterpart,
                    "outcome": "pass" if matched else "fail",
                }
            )
            if not matched:
                failures.append(
                    f"{document_name}: {field_name.replace('_', ' ')} differs from invoice."
                )

    invoice_lines = _line_map(invoice)
    if not invoice_lines:
        warnings.append("Invoice line items could not be extracted.")
    elif len(invoice_lines) != len(invoice.line_items):
        warnings.append(
            "Invoice has duplicate normalized line descriptions; line matching is ambiguous."
        )

    for document_name, document in supporting:
        if document is None:
            continue
        support_lines = _line_map(document)
        if not support_lines:
            warnings.append(
                f"{document_name.replace('_', ' ').title()} line items could not be extracted."
            )
            continue
        if len(support_lines) != len(document.line_items):
            warnings.append(
                f"{document_name.replace('_', ' ').title()} has duplicate normalized "
                "line descriptions; matching is ambiguous."
            )
            continue
        if not invoice_lines:
            continue

        missing = sorted(set(invoice_lines) - set(support_lines))
        extra = sorted(set(support_lines) - set(invoice_lines))
        if missing or extra:
            failures.append(
                f"{document_name}: line descriptions differ "
                f"(missing {len(missing)}, extra {len(extra)})."
            )
            details.append(
                {
                    "comparison": f"{document_name}.line_descriptions",
                    "missing": missing,
                    "extra": extra,
                    "outcome": "fail",
                }
            )

        for description in sorted(set(invoice_lines) & set(support_lines)):
            left = invoice_lines[description]
            right = support_lines[description]
            if len(left) != 1 or len(right) != 1:
                warnings.append(
                    f"{document_name}: {description} is ambiguous and was not compared."
                )
                continue
            invoice_item = left[0]
            support_item = right[0]
            for field_name in ("quantity", "unit_price", "line_total"):
                _compare_decimal(
                    document_name,
                    f"{description}.{field_name}",
                    getattr(invoice_item, field_name),
                    getattr(support_item, field_name),
                    tolerance,
                    details,
                    failures,
                )

        invoice_subtotal = invoice.subtotal
        if invoice_subtotal is None:
            warnings.append(
                "Invoice subtotal is unavailable for a supporting-document total comparison."
            )
        else:
            support_total = sum((item.line_total for item in document.line_items), Decimal("0"))
            _compare_decimal(
                document_name,
                f"invoice subtotal vs {document_name} line-item total",
                invoice_subtotal,
                support_total,
                tolerance,
                details,
                failures,
            )

    return _check("three_way_match", failures=failures, warnings=warnings, details=details)


def _arithmetic_tax(invoice: InvoiceExtraction, tolerance: Decimal) -> CheckResult:
    failures: list[str] = []
    warnings: list[str] = []
    details: list[dict[str, object]] = []

    if not invoice.line_items:
        warnings.append("Invoice line items are unavailable; line arithmetic was not checked.")
    else:
        for item in invoice.line_items:
            _compare_decimal(
                "arithmetic_tax",
                f"{item.description}.quantity × unit_price vs line_total",
                item.quantity * item.unit_price,
                item.line_total,
                tolerance,
                details,
                failures,
            )
        if invoice.subtotal is None:
            warnings.append("Invoice subtotal is unavailable; line-item sum was not checked.")
        else:
            line_sum = sum((item.line_total for item in invoice.line_items), Decimal("0"))
            _compare_decimal(
                "arithmetic_tax",
                "sum of line totals vs subtotal",
                invoice.subtotal,
                line_sum,
                tolerance,
                details,
                failures,
            )

    if invoice.subtotal is None or invoice.tax_amount is None or invoice.total_amount is None:
        warnings.append(
            "Subtotal, aggregate tax, or total is unavailable; subtotal + tax was not checked."
        )
    else:
        _compare_decimal(
            "arithmetic_tax",
            "subtotal + aggregate tax vs total",
            invoice.subtotal + invoice.tax_amount,
            invoice.total_amount,
            tolerance,
            details,
            failures,
        )
    return _check(
        "arithmetic_tax",
        failures=failures,
        warnings=warnings,
        details=details,
        notes=["No statutory tax rate or tax liability is inferred from the aggregate tax."],
    )


def _gstin_check(invoice: InvoiceExtraction, lookup: GSTINLookup) -> CheckResult:
    failures: list[str] = []
    warnings: list[str] = []
    details: list[dict[str, object]] = []
    for party, gstin, name in (
        ("supplier", invoice.supplier_tax_id, invoice.supplier_name),
        ("buyer", invoice.buyer_tax_id, invoice.buyer_name),
    ):
        if not gstin:
            warnings.append(f"{party.title()} GSTIN was not extracted.")
            continue
        normalized_id = gstin.strip().upper()
        if not _GSTIN_PATTERN.fullmatch(normalized_id):
            failures.append(f"{party.title()} GSTIN does not match the expected structural format.")
            details.append(
                {"party": party, "gstin": normalized_id, "format": "invalid", "outcome": "fail"}
            )
            continue
        matched_name = lookup.lookup(normalized_id)
        if matched_name is None:
            warnings.append(f"{party.title()} GSTIN is absent from the local simulated lookup.")
            details.append(
                {
                    "party": party,
                    "gstin": normalized_id,
                    "format": "valid",
                    "lookup": "unknown (simulated)",
                    "outcome": "warn",
                }
            )
            continue
        name_matches = bool(name) and _normalized(name or "") == _normalized(matched_name)
        details.append(
            {
                "party": party,
                "gstin": normalized_id,
                "format": "valid",
                "lookup": "match (simulated)",
                "document_name_matches_mock": name_matches,
                "outcome": "pass" if name_matches else "fail",
            }
        )
        if not name_matches:
            failures.append(
                f"{party.title()} name does not match the local simulated GSTIN fixture."
            )
    return _check(
        "gstin_format_mock_lookup",
        failures=failures,
        warnings=warnings,
        details=details,
        notes=["Lookup uses a local synthetic mock, not a government directory."],
    )


def _parse_pdf_date(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    match = _PDF_DATE_PATTERN.fullmatch(value.strip())
    if not match:
        return None
    year, month, day, hour, minute, second = match.groups()[:6]
    zone = match.group(7)
    try:
        parsed = datetime(
            int(year),
            int(month or "1"),
            int(day or "1"),
            int(hour or "0"),
            int(minute or "0"),
            int(second or "0"),
        )
    except ValueError:
        return None
    if zone and zone != "Z":
        zone_match = re.fullmatch(r"([+-])(\d{2})'?((?:\d{2}))'?", zone)
        if not zone_match:
            return None
        sign, offset_hour, offset_minute = zone_match.groups()
        offset = timedelta(hours=int(offset_hour), minutes=int(offset_minute))
        if sign == "-":
            offset = -offset
        parsed -= offset
    return parsed


def _modified_after_created(metadata: Mapping[str, object] | None) -> CheckResult:
    failures: list[str] = []
    warnings: list[str] = []
    details: list[dict[str, object]] = []
    metadata = metadata or {}
    created = _parse_pdf_date(metadata.get("CreationDate"))
    modified = _parse_pdf_date(metadata.get("ModDate"))
    if created is None or modified is None:
        warnings.append(
            "CreationDate or ModDate is missing or unreadable; date forensics are inconclusive."
        )
    else:
        modified_later = modified > created
        details.append(
            {
                "creation_date": created.isoformat(),
                "modification_date": modified.isoformat(),
                "modified_after_created": modified_later,
                "outcome": "warn" if modified_later else "pass",
            }
        )
        if modified_later:
            warnings.append(
                "PDF modification metadata is later than creation metadata; "
                "this is not proof of editing."
            )
    return _check(
        "pdf_modified_after_created",
        failures=failures,
        warnings=warnings,
        details=details,
        notes=["PDF metadata is editable and is not proof of authenticity."],
    )


def _tool_family(value: str) -> str:
    normalized = _normalized(value)
    for family in (
        "reportlab",
        "adobe",
        "microsoft",
        "libreoffice",
        "ghostscript",
        "itext",
        "pypdf",
    ):
        if family in normalized:
            return family
    return normalized


def _producer_creator(metadata: Mapping[str, object] | None) -> CheckResult:
    failures: list[str] = []
    warnings: list[str] = []
    details: list[dict[str, object]] = []
    metadata = metadata or {}
    producer = metadata.get("Producer")
    creator = metadata.get("Creator")
    if (
        not isinstance(producer, str)
        or not producer.strip()
        or not isinstance(creator, str)
        or not creator.strip()
    ):
        warnings.append(
            "Producer or Creator metadata is missing; toolchain comparison is inconclusive."
        )
    else:
        producer_family = _tool_family(producer)
        creator_family = _tool_family(creator)
        mismatch = producer_family != creator_family
        details.append(
            {
                "producer": producer,
                "creator": creator,
                "producer_family": producer_family,
                "creator_family": creator_family,
                "mismatch": mismatch,
                "outcome": "warn" if mismatch else "pass",
            }
        )
        if mismatch:
            warnings.append(
                "Producer and Creator identify different tool families; this is a review "
                "signal, not proof of tampering."
            )
    return _check(
        "pdf_producer_creator_mismatch",
        failures=failures,
        warnings=warnings,
        details=details,
        notes=[
            "PDF metadata is editable; producer and creator may describe different toolchain roles."
        ],
    )


class VerificationEngine:
    def __init__(self, gstin_lookup: GSTINLookup | None = None):
        self.gstin_lookup = gstin_lookup or SyntheticGSTINLookup()

    def verify(
        self,
        invoice: InvoiceExtraction,
        purchase_order: InvoiceExtraction | None,
        delivery_receipt: InvoiceExtraction | None,
        invoice_pdf_metadata: Mapping[str, object] | None,
        tolerance: Decimal = Decimal("0.01"),
    ) -> list[CheckResult]:
        if tolerance < 0:
            raise ValueError("Verification tolerance must be non-negative.")
        return [
            _three_way_match(invoice, purchase_order, delivery_receipt, tolerance),
            _arithmetic_tax(invoice, tolerance),
            _gstin_check(invoice, self.gstin_lookup),
            _modified_after_created(invoice_pdf_metadata),
            _producer_creator(invoice_pdf_metadata),
        ]


def read_pdf_metadata(pdf_bytes: bytes) -> dict[str, object]:
    """Read metadata from a PDF byte stream; failures return an empty, inconclusive mapping."""
    from io import BytesIO

    import pdfplumber

    try:
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            return {str(key): value for key, value in (pdf.metadata or {}).items()}
    except Exception:
        return {}
