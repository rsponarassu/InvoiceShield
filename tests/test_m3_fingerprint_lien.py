"""M3 tests: fingerprinting normalization, near-duplicate detection, lien registry, concurrency."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.database import create_db_engine, init_db
from app.engines.fingerprint import (
    ExistingInvoiceCandidate,
    assess_duplicates,
    compute_invoice_fingerprint,
    levenshtein_distance,
    normalize_identifier,
    tfidf_char_cosine_similarity,
)
from app.ledger.base import AlreadyFinancedError, InvalidLienTransitionError, LienState
from app.ledger.local import LocalLedgerBackend
from app.schemas.invoice import CanonicalInvoice, LineItemSchema, PartySchema
from samples.generate import SampleDocumentSpec, generate_variant


def test_fingerprint_normalization_properties() -> None:
    """Formatting variations in IDs, invoice numbers, and currency normalize identically."""
    pepper = "test-pepper"
    fp1 = compute_invoice_fingerprint(
        supplier_tax_id="27-AAACS-1234-F1Z5",
        buyer_tax_id="29 aabcb/5678 g1z2",
        invoice_number="INV / 2026 - 0001",
        invoice_date="2026-11-01",
        total_amount=23600.0,
        currency="inr",
        pepper=pepper,
    )
    fp2 = compute_invoice_fingerprint(
        supplier_tax_id="27AAACS1234F1Z5",
        buyer_tax_id="29AABCB5678G1Z2",
        invoice_number="inv20260001",
        invoice_date="2026-11-01",
        total_amount=23600.004,
        currency="INR",
        pepper=pepper,
    )
    assert fp1 == fp2
    assert normalize_identifier("INV-2026/001 ") == "inv2026001"
    assert levenshtein_distance("inv2026001", "inv2026001a") == 1
    sim_same = tfidf_char_cosine_similarity(
        "Industrial Valve Assembly", "Industrial Valve Assembly"
    )
    assert sim_same == 1.0


def test_near_duplicate_detection() -> None:
    """Near-duplicate with tweaked invoice number and 1.5% amount change is flagged."""
    cand = ExistingInvoiceCandidate(
        invoice_id="orig-1",
        fingerprint="a" * 64,
        supplier_tax_id="27AAACS1234F1Z5",
        buyer_tax_id="29AABCB5678G1Z2",
        invoice_number="INV-2026-0001",
        total_minor=2360000,
        concat_descriptions="Industrial Valve Assembly | High-Pressure Gasket Kit",
    )
    tweaked = CanonicalInvoice(
        invoice_number="INV-2026-0001A",
        invoice_date="2026-11-01",
        due_date="2026-12-01",
        currency="INR",
        supplier=PartySchema(name="Apex", tax_id="27AAACS1234F1Z5"),
        buyer=PartySchema(name="Bharat", tax_id="29AABCB5678G1Z2"),
        line_items=[
            LineItemSchema(
                description="Industrial Valve Assembly",
                quantity=10,
                unit_price=1522.5,
                tax_rate=0.18,
                amount=15225.0,
            ),
            LineItemSchema(
                description="High-Pressure Gasket Kit",
                quantity=25,
                unit_price=203.0,
                tax_rate=0.18,
                amount=5075.0,
            ),
        ],
        subtotal=20300.0,
        tax_total=3654.0,
        total=23954.0,  # +1.5%
        po_reference="PO-1",
        extraction_confidence=0.98,
        extraction_method="text_layer",
    )
    res = assess_duplicates(
        invoice=tweaked,
        fingerprint="b" * 64,
        doc_sha256="c" * 64,
        doc_dhash=None,
        candidates=[cand],
    )
    assert res.status == "possible_duplicate"
    assert res.matched_invoice_id == "orig-1"
    assert res.similarity_score >= 0.85


def test_local_ledger_state_transitions_and_double_finance_block(test_db_session) -> None:
    """LocalLedgerBackend enforces NONE->FINANCED->SETTLED/DISPUTED and blocks double financing."""
    ledger = LocalLedgerBackend(test_db_session)
    c1 = "1" * 64
    assert ledger.check_lien(c1).state == LienState.NONE

    res = ledger.finance(c1, lender_ref="lender-a")
    assert res.state == LienState.FINANCED

    with pytest.raises(AlreadyFinancedError) as exc_info:
        ledger.finance(c1, lender_ref="lender-b")
    assert exc_info.value.current_state == LienState.FINANCED

    settled = ledger.settle(c1)
    assert settled.state == LienState.SETTLED

    with pytest.raises(InvalidLienTransitionError):
        ledger.dispute(c1)


def test_concurrent_finance_race_exactly_one_wins(tmp_path: Path) -> None:
    """Two simultaneous finance calls on the same commitment result in exactly one success."""
    db_file = tmp_path / "race.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    init_db(engine)
    session_factory = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    commitment = "f" * 64

    def _attempt(lender_ref: str) -> str:
        with session_factory() as db:
            ledger = LocalLedgerBackend(db)
            try:
                ledger.finance(commitment, lender_ref=lender_ref)
                return "SUCCESS"
            except AlreadyFinancedError:
                return "ALREADY_FINANCED"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt, "lender-a")
        f2 = pool.submit(_attempt, "lender-b")
        outcomes = sorted([f1.result(), f2.result()])

    engine.dispose()
    assert outcomes == ["ALREADY_FINANCED", "SUCCESS"]


def test_api_double_financing_409_and_registry_privacy(client: TestClient) -> None:
    """Lender B gets 409 ALREADY_FINANCED without lender_ref; registry reveals only state."""
    sup_tok = client.post("/auth/dev-login", json={"role": "supplier"}).json()["access_token"]
    lender_a = client.post(
        "/auth/dev-login", json={"role": "lender", "account_id": "lender-a"}
    ).json()["access_token"]
    lender_b = client.post(
        "/auth/dev-login", json={"role": "lender", "account_id": "lender-b"}
    ).json()["access_token"]

    triplet = generate_variant("clean", SampleDocumentSpec(invoice_number="INV-RACE-001"))
    up = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("inv.pdf", triplet.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", triplet.po_pdf, "application/pdf"),
            "delivery_receipt": ("dr.pdf", triplet.delivery_receipt_pdf, "application/pdf"),
        },
    )
    inv_id = up.json()["id"]
    fp = up.json()["fingerprint"]

    link = client.post(
        f"/invoices/{inv_id}/confirmation-link",
        headers={"Authorization": f"Bearer {sup_tok}"},
    ).json()["url"]
    client.post(link, json={"decision": "accepted"})

    # Check registry before finance -> NONE
    chk_before = client.get(
        f"/registry/check?commitment={fp}",
        headers={"Authorization": f"Bearer {lender_b}"},
    )
    assert chk_before.status_code == 200
    assert chk_before.json()["state"] == "NONE"

    # Lender A finances -> 200
    fin_a = client.post(
        f"/invoices/{inv_id}/finance",
        headers={"Authorization": f"Bearer {lender_a}"},
    )
    assert fin_a.status_code == 200
    assert fin_a.json()["status"] == "FINANCED"

    # Lender B attempts -> 409 ALREADY_FINANCED, no lender_ref leaked
    fin_b = client.post(
        f"/invoices/{inv_id}/finance",
        headers={"Authorization": f"Bearer {lender_b}"},
    )
    assert fin_b.status_code == 409
    assert fin_b.json()["error"]["code"] == "ALREADY_FINANCED"
    assert "lender-a" not in fin_b.text.lower()

    # Registry reveals only state=FINANCED, never invoice details or lender_ref
    chk_after = client.get(
        f"/registry/check?commitment={fp}",
        headers={"Authorization": f"Bearer {lender_b}"},
    )
    assert chk_after.status_code == 200
    assert chk_after.json() == {"commitment": fp, "state": "FINANCED", "exists": True}
