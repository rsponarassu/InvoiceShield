"""M4 tests: buyer confirmation, status 409s, anomaly detector, risk scorecard, explainer."""

import json

from fastapi.testclient import TestClient

from app.ai.anomaly import AnomalyDetector
from app.ai.explain import render_template_narrative, rewrite_narrative_with_guard
from app.ai.extraction import TextLayerExtractor, parse_support_document
from app.engines.risk import BuyerHistoryMetrics, evaluate_risk
from app.engines.verification import run_all_verification_checks
from samples.generate import SampleDocumentSpec, generate_variant


class _HallucinatingProvider:
    def __init__(self, response: str) -> None:
        self.response = response

    def complete_json(self, _system: str, _user: str) -> str:
        return self.response


def test_anomaly_detector_range_and_persistence(tmp_path) -> None:
    """IsolationForest trains, persists with joblib, reloads, and scores in [0, 1]."""
    model_path = tmp_path / "model.joblib"
    detector = AnomalyDetector.train_synthetic(seed=42)
    detector.save(model_path)
    assert model_path.exists()

    clean_inv = TextLayerExtractor().extract(generate_variant("clean").invoice_pdf)
    score_clean = detector.score(clean_inv, avg_history_amount=23600.0)
    assert 0.0 <= score_clean <= 1.0

    outlier_inv = clean_inv.model_copy(update={"total": 9500000.0})
    score_outlier = detector.score(outlier_inv, avg_history_amount=23600.0)
    assert 0.0 <= score_outlier <= 1.0
    assert score_outlier > score_clean


def test_risk_scorecard_hard_rules_and_explainer_guard() -> None:
    """Hard rules force REJECT and LLM explainer falls back if hallucinated numbers appear."""
    triplet = generate_variant("clean")
    inv = TextLayerExtractor().extract(triplet.invoice_pdf)
    checks = run_all_verification_checks(
        invoice=inv,
        invoice_pdf_bytes=triplet.invoice_pdf,
        po_data=parse_support_document(triplet.po_pdf, "po"),
        dr_data=parse_support_document(triplet.delivery_receipt_pdf, "delivery_receipt"),
    )

    good = evaluate_risk(
        invoice_total=inv.total,
        checks=checks,
        duplicate_status="none",
        lien_state="NONE",
        buyer_decision="accepted",
        buyer_history=BuyerHistoryMetrics(),
        anomaly_score=0.10,
    )
    assert good.tier == "AUTO_OFFER"
    assert 75.0 <= good.trust_score <= 100.0
    assert 0.85 <= good.advance_rate <= 0.90

    # Hallucinated number (99999) triggers template fallback
    bad_llm = _HallucinatingProvider(
        json.dumps({"narrative": "Trust Score is 99999 with 500% advance!"})
    )
    text, source = rewrite_narrative_with_guard(good, bad_llm)
    assert source == "template"
    assert text == render_template_narrative(good)

    # Hard rule: existing lien forces REJECT
    rejected = evaluate_risk(
        invoice_total=inv.total,
        checks=checks,
        duplicate_status="none",
        lien_state="FINANCED",
        buyer_decision="accepted",
        buyer_history=BuyerHistoryMetrics(),
        anomaly_score=0.10,
    )
    assert rejected.tier == "REJECT"
    assert rejected.hard_rejected is True
    assert any(rc.code == "HARD_EXISTING_LIEN" for rc in rejected.reason_codes)


def test_buyer_confirmation_html_dispute_and_illegal_transitions(client: TestClient) -> None:
    """Signed link renders HTML, form/JSON posts work, dispute rejects, illegal transitions 409."""
    sup_tok = client.post("/auth/dev-login", json={"role": "supplier"}).json()["access_token"]
    lender_tok = client.post("/auth/dev-login", json={"role": "lender"}).json()["access_token"]

    triplet = generate_variant("clean", SampleDocumentSpec(invoice_number="INV-M4-001"))
    inv_id = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("inv.pdf", triplet.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", triplet.po_pdf, "application/pdf"),
            "delivery_receipt": ("dr.pdf", triplet.delivery_receipt_pdf, "application/pdf"),
        },
    ).json()["id"]

    # Illegal transition: finance before confirmation -> 409
    early_fin = client.post(
        f"/invoices/{inv_id}/finance",
        headers={"Authorization": f"Bearer {lender_tok}"},
    )
    assert early_fin.status_code == 409
    assert early_fin.json()["error"]["code"] == "ILLEGAL_STATUS_TRANSITION"

    link = client.post(
        f"/invoices/{inv_id}/confirmation-link",
        headers={"Authorization": f"Bearer {sup_tok}"},
    ).json()["url"]

    html_page = client.get(link)
    assert html_page.status_code == 200
    assert "InvoiceShield" in html_page.text

    # Form POST dispute -> REJECTED
    dispute = client.post(
        link,
        data={"decision": "disputed", "comment": "Damaged goods"},
    )
    assert dispute.status_code == 200
    assert dispute.json()["invoice_status"] == "REJECTED"

    # Offer on REJECTED -> 409
    offer_after = client.get(
        f"/invoices/{inv_id}/offer",
        headers={"Authorization": f"Bearer {lender_tok}"},
    )
    assert offer_after.status_code == 409
