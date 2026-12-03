# InvoiceShield Demo Script (5-Minute Walkthrough)

> **Note:** All GSTIN lookups, buyer payment histories, ERP PO/delivery receipts, PD/LGD calibrations, and Fraud Lab datasets are **synthetic/simulated** and labelled `simulated: true`.

## Option A: One-Command Automated Demo
```powershell
python -m scripts.demo
```
This resets demo state, seeds synthetic participants and the `IsolationForest` anomaly model, executes all 12 workflow steps, and prints `[PASS]` / `[FAIL]` for each assertion.

## Option B: Live Server Walkthrough (`uvicorn`)
1. Start the server:
   ```powershell
   python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
2. Open Swagger UI at `http://localhost:8000/docs` or run requests from `docs/API_EXAMPLES.http`.
3. Walk through:
   - `POST /demo/reset` & `POST /demo/seed`
   - `POST /auth/dev-login` as `supplier`, `lender` (`lender-a`, `lender-b`), and `auditor`
   - `POST /invoices` with clean `invoice.pdf`, `po.pdf`, `delivery_receipt.pdf` (from `python -m samples.generate`)
   - `POST /invoices/{id}/confirmation-link` -> open `GET /confirm/{token}` in browser or `POST /confirm/{token}`
   - `GET /invoices/{id}/offer` -> inspect Trust Score, tier, advance rate, reason codes, and narrative
   - `POST /invoices/{id}/finance` as Lender A (`200 FINANCED`), then as Lender B (`409 ALREADY_FINANCED` without exposing `lender_ref`)
   - Re-upload tweaked copy -> flagged as `possible_duplicate`
   - `POST /audit/anchor` -> `GET /audit/proof/{event_id}` -> `POST /audit/verify`
   - `POST /audit/tamper-test` -> `POST /audit/verify` visibly detects tampering
   - `POST /fraudlab/run` -> synthetic precision/recall & per-attack breakdown
