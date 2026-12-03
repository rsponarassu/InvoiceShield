"""M8 tests: interactive Command Center UI, sample triplet endpoint, and AI Copilot."""

import json

from fastapi.testclient import TestClient

from app.ai.assistant import AssistRequest, ask_assistant
from app.ai.extraction import PaddleOCRExtractor
from app.ai.xgb_risk import AdvisoryXgbRiskModel
from app.core.rate_limit import RateLimiter
from app.engines.risk import BuyerHistoryMetrics
from app.services.object_store import LocalObjectStore
from samples.generate import SampleDocumentSpec, generate_variant


class _FakeCopilotLLM:
    def __init__(self, payload: str | Exception) -> None:
        self.payload = payload

    def complete_json(self, _sys: str, _usr: str) -> str:
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_dashboard_ui_and_sample_triplet_endpoint(client: TestClient) -> None:
    """Corporate UI renders at / and /ui with real SVG charts; sample-triplet works."""
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "InvoiceShield" in r_root.text
    assert "AudioContext" in r_root.text
    assert "renderPortfolioChart" in r_root.text
    assert "renderRiskChart" in r_root.text

    r_ui = client.get("/ui")
    assert r_ui.status_code == 200

    aud_tok = client.post("/auth/dev-login", json={"role": "auditor"}).json()["access_token"]
    r_latest = client.get("/fraudlab/latest", headers={"Authorization": f"Bearer {aud_tok}"})
    assert r_latest.status_code == 200
    assert r_latest.json() == {"run": None}

    r_smp = client.get("/demo/sample-triplet?variant=clean&invoice_number=INV-UI-1")
    assert r_smp.status_code == 200
    body = r_smp.json()
    assert body["variant"] == "clean"
    assert body["invoice_b64"]
    assert body["po_b64"]
    assert body["delivery_receipt_b64"]


def test_ai_copilot_offline_grounded_and_llm_fallback(client: TestClient, test_db_session) -> None:
    """AI Copilot answers offline using DB evidence, handles LLM errors, and stays read-only."""
    sup_tok = client.post("/auth/dev-login", json={"role": "supplier"}).json()["access_token"]
    aud_tok = client.post("/auth/dev-login", json={"role": "auditor"}).json()["access_token"]

    triplet = generate_variant("clean", SampleDocumentSpec(invoice_number="INV-AI-001"))
    inv = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("inv.pdf", triplet.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", triplet.po_pdf, "application/pdf"),
            "delivery_receipt": ("dr.pdf", triplet.delivery_receipt_pdf, "application/pdf"),
        },
    ).json()

    resp = client.post(
        "/ai/assist",
        headers={"Authorization": f"Bearer {aud_tok}"},
        json={"question": "Why was this invoice verified or flagged?", "invoice_id": inv["id"]},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["advisory_only"] is True
    assert data["provider"] == "offline_grounded"
    assert "INV-AI-001" in data["answer"]

    # Check double-financing & audit intents offline
    r_lien = client.post(
        "/ai/assist",
        headers={"Authorization": f"Bearer {aud_tok}"},
        json={"question": "Check double financing lien status", "commitment": inv["fingerprint"]},
    )
    assert r_lien.status_code == 200
    assert "NONE" in r_lien.json()["answer"]

    r_audit = client.post(
        "/ai/assist",
        headers={"Authorization": f"Bearer {aud_tok}"},
        json={"question": "What is the audit Merkle chain status?"},
    )
    assert r_audit.status_code == 200
    assert "VALID" in r_audit.json()["answer"]

    # Unit test LLM rewrite + fallback on error
    ok_res = ask_assistant(
        test_db_session,
        AssistRequest(question="Audit status?"),
        provider=_FakeCopilotLLM(json.dumps({"answer": "Grounded LLM audit summary."})),
    )
    assert ok_res.provider == "llm"
    assert ok_res.answer == "Grounded LLM audit summary."

    fb_res = ask_assistant(
        test_db_session,
        AssistRequest(question="Audit status?"),
        provider=_FakeCopilotLLM(RuntimeError("provider offline")),
    )
    assert fb_res.provider == "offline_grounded"


def test_pdf_stack_xgb_shap_irn_ratelimit_ocr_objectstore(client: TestClient, tmp_path) -> None:
    """Verify PDF stack parity: XGBoost+SHAP, IRN, RateLimiter, PaddleOCR fallback, ObjectStore."""
    # 1. Public config lists full stack
    cfg = client.get("/config/public").json()
    assert "XGBoost+SHAP (advisory)" in cfg["ml_models"]
    assert cfg["object_store_backend"] == "local"
    assert cfg["ocr_provider"] == "none"

    # 2. RateLimiter unit check
    limiter = RateLimiter(limit_per_minute=2)
    assert limiter.allow("ip-1") == (True, 1)
    assert limiter.allow("ip-1") == (True, 0)
    assert limiter.allow("ip-1") == (False, 0)

    # 3. LocalObjectStore & PaddleOCR fallback check
    store = LocalObjectStore(tmp_path / "obj")
    loc = store.put_bytes("test.enc", b"ciphertext")
    assert store.get_bytes(loc) == b"ciphertext"

    triplet = generate_variant("clean", SampleDocumentSpec(invoice_number="INV-STACK-01"))
    extracted = PaddleOCRExtractor().extract(triplet.invoice_pdf)
    assert extracted.invoice_number == "INV-STACK-01"

    # 4. XGBoost + SHAP advisory model unit + API offer check
    xgb = AdvisoryXgbRiskModel.train_synthetic(seed=42)
    adv = xgb.explain(extracted, BuyerHistoryMetrics(), avg_history_amount=23600.0)
    assert 0.0 <= adv.advisory_pd <= 1.0
    assert len(adv.attributions) == 5
    assert adv.simulated is True

    sup_tok = client.post("/auth/dev-login", json={"role": "supplier"}).json()["access_token"]
    lender_tok = client.post("/auth/dev-login", json={"role": "lender"}).json()["access_token"]
    inv = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("inv.pdf", triplet.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", triplet.po_pdf, "application/pdf"),
            "delivery_receipt": ("dr.pdf", triplet.delivery_receipt_pdf, "application/pdf"),
        },
    ).json()

    gst_check = next(
        vr for vr in inv["verification_results"] if vr["check_name"] == "gstin_validation"
    )
    assert gst_check["evidence"]["irn_lookup"]["irp_status"] == "REGISTERED_SIMULATED"
    assert len(gst_check["evidence"]["irn_lookup"]["irn"]) == 64

    link = client.post(
        f"/invoices/{inv['id']}/confirmation-link",
        headers={"Authorization": f"Bearer {sup_tok}"},
    ).json()["url"]
    client.post(link, json={"decision": "accepted"})

    offer = client.get(
        f"/invoices/{inv['id']}/offer",
        headers={"Authorization": f"Bearer {lender_tok}"},
    ).json()
    assert offer["advisory_pd_xgb"] is not None
    assert len(offer["shap_attributions"]) == 5
