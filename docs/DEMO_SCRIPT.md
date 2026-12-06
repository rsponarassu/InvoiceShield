# InvoiceShield demo script — 3 minutes

## Before the walkthrough

Run `make setup` once, then start the app with `make dev`. In a second terminal run `make seed`; this creates a fictional invoice and supporting PDFs through the real upload, extraction, deterministic verification, buyer-acceptance, and offer paths. Seeding is idempotent and does not reset unrelated local records. Confirm that the invoice is labelled synthetic. For a reproducible automated run isolated from the working database, run `make demo`; it should finish with `PASS`.

This is an unauthenticated local prototype. Use synthetic records only. Do not expose it as a production service or enter real company/personal data.

## Timed talk track

| Time | Action | Talk track |
| --- | --- | --- |
| 0:00–0:20 | Open the Overview and Supplier intake screens. | “InvoiceShield is an offline-first prototype. All sample parties and transaction values are fictional; PDFs are encrypted locally.” |
| 0:20–0:50 | In Supplier intake, open `INV-SYN-M8-001`. Review extraction confidence, uploaded synthetic invoice/PO/receipt, and the M2 verification evidence. | “The upload uses text-layer extraction and deterministic three-way and arithmetic checks. The statuses are evidence for review, not a guarantee of authenticity.” |
| 0:50–1:15 | Show the accepted buyer confirmation and offer/risk summary on the invoice record, then open the Auditor workspace. | “The seeded example has gone through the same one-time buyer acceptance and deterministic offer pipeline. History/risk inputs are simulated. State changes append local audit events.” |
| 1:15–1:45 | In the Auditor workspace, select **Verify chain**. Optionally select **Anchor pending** if events are still unanchored. | “Audit events are hash-linked and can be grouped into local Merkle anchors. These local anchors are not public-chain proofs.” |
| 1:45–2:25 | Open the Lender queue. Select **Finance as Lender A**, wait for success, then select **Try again as Lender B**. | “The local ledger accepts the first lien claim. A second lender cannot finance the same invoice commitment; the API returns HTTP 409 with a clear double-financing rejection.” |
| 2:25–2:50 | Open Fraud Lab and run the synthetic set. | “The clean case and six generated attacks are a small deterministic smoke set. The displayed precision and recall are not real-world fraud accuracy; missing documents and PDF metadata are review signals, not proof.” |
| 2:50–3:00 | Close on the Synthetic data badge and offline/local labels. | “This demonstrates the control flow only. There is no authentication, live credit data, public-chain deployment, or real financing.” |

## Reset and repeat

The local development endpoint `POST /api/demo/reset` removes only the registered synthetic seed invoice, its encrypted files, and its LocalLedger lien. It preserves non-seed invoices and retains the seed's hash-chained audit events, detached from the removed invoice. Reset is disabled outside development/test environments and refuses to erase Hardhat contract state. Then call `POST /api/demo/seed` or rerun `make seed` to restore the offer-ready sample. Do not use reset as a database-wide cleanup tool.

`make demo` is safer for automated verification: it creates a temporary database and encrypted-storage directory, forces LocalLedger, tests Lender A success and Lender B HTTP 409, checks the finance audit event, and removes the temporary state on exit.
