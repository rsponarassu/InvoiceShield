"""End-to-end InvoiceShield CLI demonstration script (`make demo`)."""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

import httpx
import typer
from fastapi.testclient import TestClient

from app.main import app
from samples.generate import SampleDocumentSpec, generate_variant

cli = typer.Typer(help="Run end-to-end InvoiceShield demo scenario with PASS/FAIL assertions.")


class _DemoRunner:
    def __init__(self, requester: Any) -> None:
        self.client = requester
        self.all_ok = True

    def check(self, label: str, condition: bool, detail: str = "") -> bool:
        tag = "PASS" if condition else "FAIL"
        suffix = f" — {detail}" if detail else ""
        typer.echo(f"[{tag}] {label}{suffix}")
        if not condition:
            self.all_ok = False
        return condition


def _login(client: Any, role: str, account_id: str = "default") -> str:
    resp = client.post("/auth/dev-login", json={"role": role, "account_id": account_id})
    resp.raise_for_status()
    return str(resp.json()["access_token"])


def _run_scenario(client: Any) -> bool:
    runner = _DemoRunner(client)

    # 1. Reset + Seed
    r_reset = client.post("/demo/reset")
    r_seed = client.post("/demo/seed")
    runner.check(
        "Step 1: Reset & Seed synthetic orgs, users, buyer history, and IsolationForest",
        r_reset.status_code == 200 and r_seed.status_code == 200,
        f"model={r_seed.json().get('anomaly_model_path')}",
    )

    sup_tok = _login(client, "supplier", "default")
    lender_a_tok = _login(client, "lender", "lender-a")
    lender_b_tok = _login(client, "lender", "lender-b")
    auditor_tok = _login(client, "auditor", "default")

    # 2. Supplier uploads clean invoice + PO + delivery receipt
    clean_spec = SampleDocumentSpec(
        invoice_number="INV-DEMO-2026-001",
        po_reference="PO-DEMO-2026-001",
        dr_number="DR-DEMO-2026-001",
    )
    clean_triplet = generate_variant("clean", clean_spec)
    r_upload = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("invoice.pdf", clean_triplet.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", clean_triplet.po_pdf, "application/pdf"),
            "delivery_receipt": (
                "delivery_receipt.pdf",
                clean_triplet.delivery_receipt_pdf,
                "application/pdf",
            ),
        },
    )
    inv_data = r_upload.json()
    inv_id = inv_data.get("id", "")
    runner.check(
        "Step 2: Supplier uploads clean invoice + PO + delivery receipt",
        r_upload.status_code == 201 and inv_data.get("status") == "VERIFIED",
        f"invoice_id={inv_id}, status={inv_data.get('status')}",
    )

    # 3. Verification results
    checks = inv_data.get("verification_results", [])
    all_passed = bool(checks) and all(c.get("outcome") == "pass" for c in checks)
    runner.check(
        "Step 3: Deterministic verification checks all pass",
        all_passed,
        f"checks={len(checks)} ({', '.join(c['check_name'] for c in checks)})",
    )

    # 4. Buyer confirms via signed link
    r_link = client.post(
        f"/invoices/{inv_id}/confirmation-link",
        headers={"Authorization": f"Bearer {sup_tok}"},
    )
    confirm_url = r_link.json().get("url", "")
    r_page = client.get(confirm_url)
    r_confirm = client.post(
        confirm_url,
        json={"decision": "accepted", "comment": "Goods verified in warehouse"},
    )
    runner.check(
        "Step 4: Buyer confirms invoice via signed link",
        r_link.status_code == 200
        and r_page.status_code == 200
        and r_confirm.status_code == 200
        and r_confirm.json().get("invoice_status") == "CONFIRMED",
        f"url={confirm_url}, status={r_confirm.json().get('invoice_status')}",
    )

    # 5. Trust Score & Offer with reason codes
    r_offer = client.get(
        f"/invoices/{inv_id}/offer",
        headers={"Authorization": f"Bearer {lender_a_tok}"},
    )
    offer = r_offer.json()
    runner.check(
        "Step 5: Trust Score and Offer generated with explainable reason codes",
        r_offer.status_code == 200
        and offer.get("tier") == "AUTO_OFFER"
        and len(offer.get("reason_codes", [])) >= 4,
        f"trust_score={offer.get('trust_score')}, tier={offer.get('tier')}, "
        f"advance={offer.get('advance_rate')}, simulated={offer.get('simulated')}",
    )

    # 6. Lender A finances
    r_fin_a = client.post(
        f"/invoices/{inv_id}/finance",
        headers={"Authorization": f"Bearer {lender_a_tok}"},
    )
    runner.check(
        "Step 6: Lender A finances invoice atomically",
        r_fin_a.status_code == 200 and r_fin_a.json().get("status") == "FINANCED",
        f"lien_state={r_fin_a.json().get('lien_state')}",
    )

    # 7. Lender B attempts same invoice -> 409 ALREADY_FINANCED (no lender_ref leaked)
    r_fin_b = client.post(
        f"/invoices/{inv_id}/finance",
        headers={"Authorization": f"Bearer {lender_b_tok}"},
    )
    err_b = r_fin_b.json().get("error", {})
    no_leak = "lender-a" not in r_fin_b.text.lower() and "lender_ref" not in r_fin_b.text.lower()
    runner.check(
        "Step 7: Lender B blocked with 409 ALREADY_FINANCED (lender_ref not revealed)",
        r_fin_b.status_code == 409 and err_b.get("code") == "ALREADY_FINANCED" and no_leak,
        f"status={r_fin_b.status_code}, code={err_b.get('code')}",
    )

    # 8. Supplier re-uploads tweaked copy -> flagged as possible_duplicate
    near_triplet = generate_variant("near_duplicate", clean_spec)
    r_near = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("invoice_tweaked.pdf", near_triplet.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", near_triplet.po_pdf, "application/pdf"),
            "delivery_receipt": (
                "delivery_receipt.pdf",
                near_triplet.delivery_receipt_pdf,
                "application/pdf",
            ),
        },
    )
    near_data = r_near.json()
    runner.check(
        "Step 8: Tweaked copy flagged as possible_duplicate",
        r_near.status_code == 201
        and near_data.get("status") == "FLAGGED"
        and near_data.get("duplicate_status") == "possible_duplicate",
        f"duplicate_status={near_data.get('duplicate_status')}, "
        f"similarity={near_data.get('duplicate_details', {}).get('similarity_score')}",
    )

    # 9. Audit batch anchored
    r_anchor = client.post(
        "/audit/anchor",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    anchor_data = r_anchor.json()
    runner.check(
        "Step 9: Audit events batched into Merkle tree and anchored on ledger",
        r_anchor.status_code == 200 and bool(anchor_data.get("merkle_root")),
        f"events={anchor_data.get('event_count')}, "
        f"root={str(anchor_data.get('merkle_root'))[:16]}...",
    )

    # 10. Merkle proof verified
    r_events = client.get(
        f"/audit/events?invoice_id={inv_id}",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    first_event_id = r_events.json()["events"][0]["id"]
    r_proof = client.get(
        f"/audit/proof/{first_event_id}",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    proof_data = r_proof.json()
    r_verify_before = client.post(
        "/audit/verify",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={
            "event_hash": proof_data.get("event_hash"),
            "proof": proof_data.get("proof"),
            "merkle_root": proof_data.get("merkle_root"),
        },
    )
    runner.check(
        "Step 10: Merkle inclusion proof and hash chain verify cleanly",
        r_proof.status_code == 200
        and proof_data.get("verified") is True
        and r_verify_before.json().get("valid") is True,
        f"event_id={first_event_id}, tx_ref={proof_data.get('tx_ref')}",
    )

    # 11. Tamper test makes verification fail
    r_tamper = client.post(
        "/audit/tamper-test",
        headers={"Authorization": f"Bearer {auditor_tok}"},
        json={"event_id": first_event_id, "tamper_note": "DEMO_TAMPER_CHECK"},
    )
    r_verify_after = client.post(
        "/audit/verify",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    verify_after = r_verify_after.json()
    runner.check(
        "Step 11: Tamper test causes audit verification to fail",
        r_tamper.status_code == 200
        and verify_after.get("valid") is False
        and len(verify_after.get("failures", [])) >= 1,
        f"failures={verify_after.get('failures')}",
    )

    # 12. Fraud Lab summary (synthetic set)
    r_fl = client.post(
        "/fraudlab/run",
        headers={"Authorization": f"Bearer {auditor_tok}"},
    )
    fl_summary = r_fl.json().get("summary", {})
    exact_rate = (
        fl_summary.get("per_attack_detection", {})
        .get("exact_duplicate", {})
        .get("detection_rate")
    )
    runner.check(
        "Step 12: Fraud Lab (synthetic set) completes with exact duplicate detection = 1.0",
        r_fl.status_code == 200
        and fl_summary.get("dataset_label") == "synthetic set"
        and exact_rate == 1.0,
        f"precision={fl_summary.get('precision')}, recall={fl_summary.get('recall')}, "
        f"false_positives={fl_summary.get('false_positives')}",
    )

    return runner.all_ok


@cli.command()
def main(
    base_url: str = typer.Option(
        "",
        "--base-url",
        help="Optional running server URL (defaults to in-process FastAPI TestClient).",
    ),
) -> None:
    """Run the complete InvoiceShield walkthrough and exit 0 iff all checks pass."""
    run_fn: Callable[[Any], bool] = _run_scenario
    if base_url:
        with httpx.Client(base_url=base_url.rstrip("/"), timeout=30.0) as client:
            ok = run_fn(client)
    else:
        with TestClient(app) as client:
            ok = run_fn(client)

    if not ok:
        typer.echo("\nDEMO RESULT: FAILED")
        sys.exit(1)
    typer.echo("\nDEMO RESULT: ALL STEPS PASSED")


if __name__ == "__main__":
    cli()
