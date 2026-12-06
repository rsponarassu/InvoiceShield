from __future__ import annotations

import base64
import os
import secrets
import sys
import tempfile
from pathlib import Path


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="invoiceshield-demo-") as temporary:
        root = Path(temporary)
        os.environ["DATABASE_URL"] = f"sqlite:///{root / 'demo.db'}"
        os.environ["STORAGE_DIR"] = str(root / "encrypted")
        os.environ["INVOICESHIELD_WRAPPING_KEY_BASE64"] = base64.b64encode(
            secrets.token_bytes(32)
        ).decode("ascii")
        os.environ["INVOICESHIELD_FINGERPRINT_PEPPER"] = secrets.token_hex(32)
        os.environ["INVOICESHIELD_CONFIRMATION_SIGNING_SECRET"] = secrets.token_urlsafe(48)
        os.environ["INVOICESHIELD_LEDGER_BACKEND"] = "local"
        os.environ["ENVIRONMENT"] = "test"

        from fastapi.testclient import TestClient

        from app.main import app

        with TestClient(app) as client:
            reset = client.post("/api/demo/reset")
            if reset.status_code != 200:
                print(
                    f"Demo reset failed (HTTP {reset.status_code}): {reset.text}", file=sys.stderr
                )
                return 1

            seeded = client.post("/api/demo/seed")
            if seeded.status_code != 200:
                print(
                    f"Demo seed failed (HTTP {seeded.status_code}): {seeded.text}", file=sys.stderr
                )
                return 1
            invoice = seeded.json()
            invoice_id = invoice["invoice_id"]
            if invoice["status"] != "OFFERED":
                print(f"Seed invoice is not offer-ready: {invoice['status']}", file=sys.stderr)
                return 1

            first = client.post(
                f"/api/invoices/{invoice_id}/finance", json={"lender_ref": "Lender A"}
            )
            if first.status_code != 200 or first.json().get("status") != "FINANCED":
                print(
                    f"Lender A finance failed (HTTP {first.status_code}): {first.text}",
                    file=sys.stderr,
                )
                return 1

            second = client.post(
                f"/api/invoices/{invoice_id}/finance", json={"lender_ref": "Lender B"}
            )
            detail = second.json().get("detail", "")
            if second.status_code != 409 or "double financing is blocked" not in detail:
                print(
                    f"Expected Lender B HTTP 409 double-financing rejection; got "
                    f"HTTP {second.status_code}: {second.text}",
                    file=sys.stderr,
                )
                return 1

            events = client.get("/api/audit/events", params={"invoice_id": invoice_id})
            if events.status_code != 200 or not any(
                event["event_type"] == "finance.lien_claimed" for event in events.json()
            ):
                print(
                    "Expected finance action was not recorded in the audit trail.", file=sys.stderr
                )
                return 1

            print("InvoiceShield synthetic double-financing demo")
            print(
                f"Seeded {invoice['invoice_number']} through upload, verification, "
                "buyer acceptance, and offer."
            )
            print("Lender A: HTTP 200 — lien claimed.")
            print("Lender B: HTTP 409 — double financing is blocked.")
            print("Audit trail: finance.lien_claimed event present.")
            print("PASS: one lender financed; the second lender was blocked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
