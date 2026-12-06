from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import pytest

from app.engines.extraction_schema import InvoiceExtraction
from app.engines.extractor import TextLayerExtractor
from app.engines.verifier import CheckResult, VerificationEngine, read_pdf_metadata
from scripts.generate_samples import DOCUMENTS, generate_pdf


def extracted_document(tmp_path: Path, name: str, lines: list[str]) -> InvoiceExtraction:
    path = tmp_path / name
    generate_pdf(path, lines)
    return TextLayerExtractor().extract(path.read_bytes())


def synthetic_documents(
    tmp_path: Path,
) -> tuple[InvoiceExtraction, InvoiceExtraction, InvoiceExtraction]:
    invoice = extracted_document(tmp_path, "invoice.pdf", DOCUMENTS["invoice"])
    purchase_order = extracted_document(tmp_path, "purchase_order.pdf", DOCUMENTS["purchase_order"])
    delivery_receipt = extracted_document(
        tmp_path, "delivery_receipt.pdf", DOCUMENTS["delivery_receipt"]
    )
    return invoice, purchase_order, delivery_receipt


def results_by_name(
    invoice: InvoiceExtraction,
    purchase_order: InvoiceExtraction | None,
    delivery_receipt: InvoiceExtraction | None,
    metadata: Mapping[str, object] | None,
    tolerance: Decimal = Decimal("0.01"),
) -> dict[str, CheckResult]:
    return {
        result.check_name: result
        for result in VerificationEngine().verify(
            invoice, purchase_order, delivery_receipt, metadata, tolerance
        )
    }


def test_all_checks_pass_for_complete_synthetic_three_way_match(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    results = results_by_name(
        invoice,
        purchase_order,
        delivery_receipt,
        {
            "CreationDate": "D:20260115120000Z",
            "ModDate": "D:20260115120000Z",
            "Producer": "ReportLab PDF Library",
            "Creator": "ReportLab",
        },
    )

    assert set(results) == {
        "three_way_match",
        "arithmetic_tax",
        "gstin_format_mock_lookup",
        "pdf_modified_after_created",
        "pdf_producer_creator_mismatch",
    }
    assert all(result.outcome == "pass" for result in results.values())
    assert all(result.weight == 20 and result.evidence["summary"] for result in results.values())
    assert results["gstin_format_mock_lookup"].evidence["notes"]


def test_missing_supporting_documents_are_warn_not_pass_or_fail(tmp_path: Path) -> None:
    invoice, _, _ = synthetic_documents(tmp_path)
    results = results_by_name(invoice, None, None, {})

    assert results["three_way_match"].outcome == "warn"
    assert any(
        "not provided" in warning for warning in results["three_way_match"].evidence["warnings"]
    )
    assert results["pdf_modified_after_created"].outcome == "warn"


def test_party_and_line_mismatches_fail_three_way_match(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    changed_item = purchase_order.line_items[0].model_copy(update={"quantity": Decimal("99")})
    changed_po = purchase_order.model_copy(
        update={"supplier_name": "Different Synthetic Supplier", "line_items": [changed_item]}
    )
    result = results_by_name(invoice, changed_po, delivery_receipt, {})["three_way_match"]

    assert result.outcome == "fail"
    assert any("supplier name differs" in failure for failure in result.evidence["failures"])
    assert any("quantity" in failure.lower() for failure in result.evidence["failures"])


def test_configurable_absolute_tolerance_accepts_boundary_and_rejects_outside(
    tmp_path: Path,
) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    item = purchase_order.line_items[0].model_copy(update={"quantity": Decimal("100.01")})
    boundary_po = purchase_order.model_copy(update={"line_items": [item]})
    engine = VerificationEngine()
    at_boundary = engine.verify(invoice, boundary_po, delivery_receipt, {}, Decimal("0.01"))
    assert (
        next(result for result in at_boundary if result.check_name == "three_way_match").outcome
        == "pass"
    )

    item = purchase_order.line_items[0].model_copy(update={"quantity": Decimal("100.011")})
    outside_po = purchase_order.model_copy(update={"line_items": [item]})
    outside = engine.verify(invoice, outside_po, delivery_receipt, {}, Decimal("0.01"))
    assert (
        next(result for result in outside if result.check_name == "three_way_match").outcome
        == "fail"
    )
    with pytest.raises(ValueError, match="non-negative"):
        engine.verify(invoice, purchase_order, delivery_receipt, {}, Decimal("-0.01"))


def test_arithmetic_and_aggregate_tax_inconsistency_fail(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    invalid = invoice.model_copy(update={"total_amount": Decimal("11801.00")})
    results = results_by_name(invalid, purchase_order, delivery_receipt, {})

    assert results["arithmetic_tax"].outcome == "fail"
    assert any(
        "subtotal + aggregate tax" in failure
        for failure in results["arithmetic_tax"].evidence["failures"]
    )


def test_line_product_mismatch_fails_and_missing_arithmetic_warns(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    invalid_item = invoice.line_items[0].model_copy(update={"line_total": Decimal("9999.00")})
    invalid_invoice = invoice.model_copy(update={"line_items": [invalid_item]})
    invalid = results_by_name(invalid_invoice, purchase_order, delivery_receipt, {})
    assert invalid["arithmetic_tax"].outcome == "fail"
    assert any(
        "quantity × unit_price" in failure
        for failure in invalid["arithmetic_tax"].evidence["failures"]
    )

    empty_invoice = InvoiceExtraction()
    incomplete = results_by_name(empty_invoice, None, None, {})
    assert incomplete["arithmetic_tax"].outcome == "warn"
    assert incomplete["gstin_format_mock_lookup"].outcome == "warn"


def test_invalid_and_unknown_gstin_are_distinguished(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    invalid = invoice.model_copy(update={"supplier_tax_id": "not-a-gstin"})
    invalid_result = results_by_name(invalid, purchase_order, delivery_receipt, {})[
        "gstin_format_mock_lookup"
    ]
    assert invalid_result.outcome == "fail"
    assert any("structural format" in failure for failure in invalid_result.evidence["failures"])

    unknown = invoice.model_copy(update={"supplier_tax_id": "27ABCDE1234F1Z9"})
    unknown_result = results_by_name(unknown, purchase_order, delivery_receipt, {})[
        "gstin_format_mock_lookup"
    ]
    assert unknown_result.outcome == "warn"
    assert any("simulated lookup" in warning for warning in unknown_result.evidence["warnings"])


def test_mock_gstin_name_mismatch_fails(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    altered = invoice.model_copy(update={"supplier_name": "Other Synthetic Supplier"})
    result = results_by_name(altered, purchase_order, delivery_receipt, {})[
        "gstin_format_mock_lookup"
    ]
    assert result.outcome == "fail"
    assert any(
        "local simulated GSTIN fixture" in failure for failure in result.evidence["failures"]
    )


def test_pdf_date_and_toolchain_anomalies_are_warnings(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    metadata = {
        "CreationDate": "D:20260115120000Z",
        "ModDate": "D:20260116120000Z",
        "Producer": "Tool Alpha 1.0",
        "Creator": "Tool Beta 2.0",
    }
    results = results_by_name(invoice, purchase_order, delivery_receipt, metadata)

    assert results["pdf_modified_after_created"].outcome == "warn"
    assert results["pdf_producer_creator_mismatch"].outcome == "warn"
    assert results["pdf_modified_after_created"].evidence["notes"]


def test_pdf_date_parser_handles_offset_and_inconclusive_metadata(tmp_path: Path) -> None:
    invoice, purchase_order, delivery_receipt = synthetic_documents(tmp_path)
    earlier = results_by_name(
        invoice,
        purchase_order,
        delivery_receipt,
        {"CreationDate": "D:20260115120000+05'30'", "ModDate": "D:20260115060000Z"},
    )
    assert earlier["pdf_modified_after_created"].outcome == "pass"
    incomplete = results_by_name(
        invoice, purchase_order, delivery_receipt, {"CreationDate": "invalid"}
    )
    assert incomplete["pdf_modified_after_created"].outcome == "warn"


def test_metadata_reader_returns_mapping_for_synthetic_pdf(tmp_path: Path) -> None:
    path = tmp_path / "invoice.pdf"
    generate_pdf(path, DOCUMENTS["invoice"])

    metadata = read_pdf_metadata(path.read_bytes())

    assert isinstance(metadata, dict)
    assert "Creator" in metadata or "Producer" in metadata
