"""M2 tests: deterministic verification checks and /invoices upload verification flow."""

from fastapi.testclient import TestClient

from app.ai.extraction import TextLayerExtractor, parse_support_document
from app.engines.verification import run_all_verification_checks
from app.schemas.invoice import VerificationOutcome
from samples.generate import generate_variant


def _check_map(results):
    return {r.check_name: r for r in results}


def test_verification_clean_triplet_passes() -> None:
    """Clean invoice + PO + delivery receipt passes every deterministic check."""
    triplet = generate_variant("clean")
    inv = TextLayerExtractor().extract(triplet.invoice_pdf)
    po = parse_support_document(triplet.po_pdf, "po")
    dr = parse_support_document(triplet.delivery_receipt_pdf, "delivery_receipt")

    results = run_all_verification_checks(
        invoice=inv,
        invoice_pdf_bytes=triplet.invoice_pdf,
        po_data=po,
        dr_data=dr,
    )
    by_name = _check_map(results)
    assert all(r.outcome == VerificationOutcome.PASS for r in results)
    assert by_name["gstin_validation"].simulated is True
    assert by_name["gstin_validation"].evidence["simulated"] is True


def test_verification_catches_every_tampered_variant() -> None:
    """Each verification check catches its corresponding attack variant."""
    # 1. Inflated amount vs PO
    t_inf = generate_variant("inflated_amount")
    res_inf = _check_map(
        run_all_verification_checks(
            invoice=TextLayerExtractor().extract(t_inf.invoice_pdf),
            invoice_pdf_bytes=t_inf.invoice_pdf,
            po_data=parse_support_document(t_inf.po_pdf, "po"),
            dr_data=parse_support_document(t_inf.delivery_receipt_pdf, "delivery_receipt"),
        )
    )
    assert res_inf["three_way_match_po"].outcome == VerificationOutcome.FAIL

    # 2. Missing delivery receipt
    t_mdr = generate_variant("missing_delivery_receipt")
    res_mdr = _check_map(
        run_all_verification_checks(
            invoice=TextLayerExtractor().extract(t_mdr.invoice_pdf),
            invoice_pdf_bytes=t_mdr.invoice_pdf,
            po_data=parse_support_document(t_mdr.po_pdf, "po"),
            dr_data=None,
        )
    )
    assert res_mdr["three_way_match_delivery"].outcome == VerificationOutcome.FAIL

    # 3. Forged PO supplier
    t_fpo = generate_variant("forged_po_supplier")
    res_fpo = _check_map(
        run_all_verification_checks(
            invoice=TextLayerExtractor().extract(t_fpo.invoice_pdf),
            invoice_pdf_bytes=t_fpo.invoice_pdf,
            po_data=parse_support_document(t_fpo.po_pdf, "po"),
            dr_data=parse_support_document(t_fpo.delivery_receipt_pdf, "delivery_receipt"),
        )
    )
    assert res_fpo["three_way_match_po"].outcome == VerificationOutcome.FAIL

    # 4. Arithmetic mismatch
    t_math = generate_variant("bad_arithmetic")
    res_math = _check_map(
        run_all_verification_checks(
            invoice=TextLayerExtractor().extract(t_math.invoice_pdf),
            invoice_pdf_bytes=t_math.invoice_pdf,
            po_data=parse_support_document(t_math.po_pdf, "po"),
            dr_data=parse_support_document(t_math.delivery_receipt_pdf, "delivery_receipt"),
        )
    )
    assert res_math["arithmetic_and_tax"].outcome == VerificationOutcome.FAIL

    # 5. Bad GSTIN
    t_gst = generate_variant("bad_gstin")
    res_gst = _check_map(
        run_all_verification_checks(
            invoice=TextLayerExtractor().extract(t_gst.invoice_pdf),
            invoice_pdf_bytes=t_gst.invoice_pdf,
            po_data=parse_support_document(t_gst.po_pdf, "po"),
            dr_data=parse_support_document(t_gst.delivery_receipt_pdf, "delivery_receipt"),
        )
    )
    assert res_gst["gstin_validation"].outcome == VerificationOutcome.FAIL

    # 6. Edited PDF metadata
    t_meta = generate_variant("edited_pdf_metadata")
    res_meta = _check_map(
        run_all_verification_checks(
            invoice=TextLayerExtractor().extract(t_meta.invoice_pdf),
            invoice_pdf_bytes=t_meta.invoice_pdf,
            po_data=parse_support_document(t_meta.po_pdf, "po"),
            dr_data=parse_support_document(t_meta.delivery_receipt_pdf, "delivery_receipt"),
        )
    )
    assert res_meta["pdf_forensics"].outcome == VerificationOutcome.FAIL

    # 7. Bad dates
    t_date = generate_variant("bad_dates")
    res_date = _check_map(
        run_all_verification_checks(
            invoice=TextLayerExtractor().extract(t_date.invoice_pdf),
            invoice_pdf_bytes=t_date.invoice_pdf,
            po_data=parse_support_document(t_date.po_pdf, "po"),
            dr_data=parse_support_document(t_date.delivery_receipt_pdf, "delivery_receipt"),
        )
    )
    assert res_date["date_logic"].outcome == VerificationOutcome.FAIL


def test_upload_invoice_api_verified_and_flagged(client: TestClient) -> None:
    """POST /invoices marks clean uploads VERIFIED and bad uploads FLAGGED; enforces RBAC."""
    lender_tok = client.post("/auth/dev-login", json={"role": "lender"}).json()["access_token"]
    sup_tok = client.post("/auth/dev-login", json={"role": "supplier"}).json()["access_token"]

    clean = generate_variant("clean")
    forbidden = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {lender_tok}"},
        files={"invoice": ("inv.pdf", clean.invoice_pdf, "application/pdf")},
    )
    assert forbidden.status_code == 403

    r_ok = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("inv.pdf", clean.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", clean.po_pdf, "application/pdf"),
            "delivery_receipt": ("dr.pdf", clean.delivery_receipt_pdf, "application/pdf"),
        },
    )
    assert r_ok.status_code == 201
    assert r_ok.json()["status"] == "VERIFIED"

    edited = generate_variant("edited_pdf_metadata")
    r_flagged = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("edited.pdf", edited.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", edited.po_pdf, "application/pdf"),
            "delivery_receipt": ("dr.pdf", edited.delivery_receipt_pdf, "application/pdf"),
        },
    )
    assert r_flagged.status_code == 201
    assert r_flagged.json()["status"] == "FLAGGED"
