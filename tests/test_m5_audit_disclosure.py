"""M5 tests: hash-chained audit events, Merkle proofs (odd/even/tamper), and disclosure tokens."""

from fastapi.testclient import TestClient

from app.engines.audit import build_merkle_tree, verify_merkle_proof
from samples.generate import SampleDocumentSpec, generate_variant


def test_merkle_tree_odd_and_tampered_proofs() -> None:
    """Merkle tree verifies valid proofs for odd/even leaf counts and rejects tampered leaves."""
    for count in (1, 3, 5, 6):
        leaves = [f"{i:064x}" for i in range(1, count + 1)]
        root, proofs = build_merkle_tree(leaves)
        for idx, leaf in enumerate(leaves):
            assert verify_merkle_proof(
                event_hash_hex=leaf,
                proof=proofs[idx],
                merkle_root_hex=root,
            )
            tampered_leaf = f"{(idx + 99):064x}"
            assert not verify_merkle_proof(
                event_hash_hex=tampered_leaf,
                proof=proofs[idx],
                merkle_root_hex=root,
            )


def test_audit_anchor_verify_tamper_and_disclosure_tokens(client: TestClient) -> None:
    """Audit trail anchors, verifies, detects tampering, and disclosure tokens decrypt PDFs."""
    sup_tok = client.post("/auth/dev-login", json={"role": "supplier"}).json()["access_token"]
    aud_tok = client.post("/auth/dev-login", json={"role": "auditor"}).json()["access_token"]

    triplet = generate_variant("clean", SampleDocumentSpec(invoice_number="INV-M5-001"))
    inv_resp = client.post(
        "/invoices",
        headers={"Authorization": f"Bearer {sup_tok}"},
        files={
            "invoice": ("inv.pdf", triplet.invoice_pdf, "application/pdf"),
            "po": ("po.pdf", triplet.po_pdf, "application/pdf"),
            "delivery_receipt": ("dr.pdf", triplet.delivery_receipt_pdf, "application/pdf"),
        },
    ).json()
    inv_id = inv_resp["id"]
    doc_id = inv_resp["documents"][0]["id"]

    # Non-auditor cannot mint disclosure token
    forbid_tok = client.post(
        f"/documents/{doc_id}/disclosure-token",
        headers={"Authorization": f"Bearer {sup_tok}"},
    )
    assert forbid_tok.status_code == 403

    # Auditor mints disclosure token and downloads exact original PDF
    disc = client.post(
        f"/documents/{doc_id}/disclosure-token",
        headers={"Authorization": f"Bearer {aud_tok}"},
    )
    assert disc.status_code == 200
    dl = client.get(disc.json()["url"])
    assert dl.status_code == 200
    assert dl.content == triplet.invoice_pdf

    # Bad disclosure token rejected
    bad_dl = client.get(f"/documents/{doc_id}?token=invalid-token")
    assert bad_dl.status_code == 403

    # Anchor audit batch and verify proof
    anchor = client.post("/audit/anchor", headers={"Authorization": f"Bearer {aud_tok}"})
    assert anchor.status_code == 200
    assert anchor.json()["event_count"] >= 2

    events = client.get(
        f"/audit/events?invoice_id={inv_id}",
        headers={"Authorization": f"Bearer {aud_tok}"},
    ).json()["events"]
    ev_id = events[0]["id"]

    proof = client.get(
        f"/audit/proof/{ev_id}",
        headers={"Authorization": f"Bearer {aud_tok}"},
    )
    assert proof.status_code == 200
    assert proof.json()["verified"] is True

    chain_ok = client.get("/audit/chain-status", headers={"Authorization": f"Bearer {aud_tok}"})
    assert chain_ok.status_code == 200
    assert chain_ok.json()["valid"] is True

    # Tamper test makes verification visibly fail
    tamper = client.post(
        "/audit/tamper-test",
        headers={"Authorization": f"Bearer {aud_tok}"},
        json={"event_id": ev_id},
    )
    assert tamper.status_code == 200

    chain_bad = client.post("/audit/verify", headers={"Authorization": f"Bearer {aud_tok}"})
    assert chain_bad.status_code == 200
    assert chain_bad.json()["valid"] is False
    assert chain_bad.json()["failures"][0]["reason"] == "PAYLOAD_HASH_MISMATCH"
