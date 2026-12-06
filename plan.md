# InvoiceShield — M0 Plan

## Scope and approach

Implement **M0 Scaffold only** from the supplied InvoiceShield specification. The repository was empty at initialization; the only available product spec is the attached `pasted_content.txt`. No `InvoiceShield_MVP_v2_Double_Financing.md` exists in the repository or provided attachment, so there is no overriding spec and no identified conflict. M0 delivers a recognizable, locally runnable project structure, FastAPI health endpoint, React shell, initial SQLAlchemy domain models and settings, lint/test configuration, README and one passing automated test. No financing workflow, OCR/LLM, external services, chain contracts, or later milestones are implemented in this milestone.

Use Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.x and SQLite for the backend; React 18, Vite and TypeScript for the frontend. Keep the runtime local and offline after dependencies are installed. `make setup` is the one-time dependency setup; `make dev` starts the local backend and frontend. External integration points remain absent until their milestone. Avoid managed database/server dependencies. Synthetic data only.

## Structure

- `backend/app/api`: FastAPI route modules.
- `backend/app/core`: settings and shared configuration.
- `backend/app/models`: initial SQLAlchemy entities.
- `backend/app/engines`, `ledger`, `services`: reserved package boundaries for later milestones.
- `backend/tests`: pytest tests.
- `backend/scripts`: backend utilities.
- `frontend/src`: React application shell and styles.
- `frontend/public`: static assets and Webdev route manifest.
- `samples`, `contracts`, `docs`: reserved for the later milestones; `docs/ASSUMPTIONS.md` is created now.
- Root `Makefile`, `.env.example`, `.gitignore`, and `README.md`: setup, development, tests, seeding/demo entry points, configuration and project guide.

## Design direction

Options considered: **(a)** restrained financial-control-room with paper-white surfaces and ledger-green accents (probability 0.071); **(b)** midnight crypto-terminal with electric violet highlights (0.018); **(c)** warm editorial invoice desk with terracotta accents (0.094). Choose **(a)** to signal trust, legibility and auditability without crypto theatrics.

- **Design movement:** contemporary financial control-room, softened with editorial whitespace.
- **Core principles:** evidence before action; status is legible at a glance; accessible contrast; simulated data never masquerades as verified external data.
- **Color philosophy:** ink/navy anchors trust, warm white makes dense records readable, ledger green denotes verified/pass states; amber and red are reserved for warnings/failures.
- **Layout paradigm:** left rail plus a broad work surface; a compact top bar carries role/context and simulation disclosure.
- **Signature elements:** monospaced audit/event identifiers; restrained evidence/status chips; a thin ledger-green rule for active navigation.
- **Interaction philosophy:** clear, low-surprise controls; no action affordance for unfinished workflows; explicit loading, empty and error feedback as features arrive.
- **Animation:** brief opacity/position transitions only; respect reduced-motion preferences; no decorative motion.
- **Typography:** system sans for interface hierarchy and a system monospace for identifiers and technical evidence.
- **Brand essence:** offline-first invoice finance controls for suppliers, buyers, lenders and auditors; explainable and cross-lender double-financing-aware. Personality: precise, calm, accountable.
- **Brand voice:** concise and evidence-led. Example: “Every decision leaves a trace.” “External lookups are simulated in this prototype.”
- **Wordmark/logo:** compact shield outline intersected by a ledger check-line, beside the InvoiceShield name.
- **Signature brand color:** ledger green `#167A63`.

## M0 decisions and assumptions

1. The attached brief is the source of truth because no repository or separate MVP-v2 override file was present.
2. The repository starts empty; existing code, conventions and tests do not exist to preserve.
3. SQLite and environment-based settings are the local defaults; no hosted services or credentials are needed.
4. M0's model scaffold establishes representative core entities and shared metadata only; detailed domain constraints and full workflow behavior belong to their named later milestones.
5. `make setup` may download packages once; runtime operation after setup must not call paid APIs or require network services.
6. For M0, `make test` runs backend tests and frontend type/build checks; future Solidity tests join it when contracts are introduced.
7. The root package manager is pinned and lockfile-backed; frontend dependency installation is separate from backend Python installation.
8. The local ledger is not implemented in M0; its module boundary is reserved for M3.

## Stop condition

After M0, run the available tests/checks, update README with implemented/not-implemented status and run instructions, then stop and report what works, how to run it, and what remains. Do not start M1 without the user's “continue.”


# M1 Plan — Ingest and extraction

## Scope

Implement only M1 from the product brief: multipart invoice upload with optional purchase order and delivery receipt PDFs; server-side PDF signature/size validation; encrypted local document storage; deterministic PDF text-layer extraction into a Pydantic schema; persisted invoice/document records; synthetic PDF generator; and supplier upload/list/detail UI. Do not implement M2 three-way matching, arithmetic/tax verification, GSTIN lookup, PDF forensics, or any lender decision.

## Technical decisions

- Use `python-multipart` for FastAPI uploads, `pdfplumber` for PDF text-layer reading, `reportlab` for synthetic sample PDFs, and `cryptography` AES-GCM for authenticated encryption.
- Generate a random 256-bit data-encryption key per document and wrap it with a local master key from `INVOICESHIELD_WRAPPING_KEY_BASE64`. `make setup` generates a local-only key in the ignored `.env` file if one is absent; never commit that file/key. Store encrypted bytes under generated UUID filenames with restrictive permissions, and persist only the relative path, digest, file metadata and wrapped-key envelope in SQLite.
- Keep user-supplied names out of storage paths; enforce a bounded upload size and `%PDF-` signature check. Invoice extraction is performed only from decrypted bytes in memory. Optional PO and delivery receipt files are encrypted and linked but not matched until M2.
- Use a pure `TextLayerExtractor` interface returning a Pydantic-validated `InvoiceExtraction`. Missing/unreadable fields are preserved as absent and produce low confidence/reason strings; no LLM or OCR is called in M1.
- Create SQLite tables during API startup. This is a local prototype schema, not a migration system; M0 had not created a database. Tests use isolated temporary SQLite storage.
- Enable the supplier intake navigation and a responsive drag/drop multi-file form with list/detail states. Label the dataset synthetic and warn against uploading actual personal/company records.

## M1 assumptions and boundaries

The invoice file is required; purchase order and delivery receipt are optional. PDF is the only supported upload type in M1. Files are accepted only for this local synthetic prototype, not an authorized document-ingestion service. Successful upload records begin `SUBMITTED`; low-confidence extraction does not imply a fraud/verification failure. API extraction provides field/schema validation only; all substantive matching and financial checks remain for M2. Generated sample entities and business details are fictional and clearly labeled synthetic.

## M1 stop condition

Run backend tests, frontend typecheck/lint/production build, exercise the API upload/list/detail flow and route manifest, fix failures, update README with verified behavior and limitations, and stop. Do not start M2 without another explicit “continue.”


# M2 Plan — Automated verification

## Scope and behavior

Implement only M2: deterministic three-way invoice/PO/delivery-receipt checks, arithmetic/tax consistency, GSTIN format plus a clearly simulated local lookup, PDF creation/modification and producer/creator metadata checks, persisted `{check, outcome, weight, evidence}` results, and a supplier-facing evidence checklist. Verification runs during upload after extraction; no financing decision, risk score, M3 fingerprint/dedup or lien behavior is added. Missing/ambiguous fields are `warn`, concrete contradictions are `fail`, and consistent inputs are `pass`.

## Technical decisions

- Add a pure verification engine under `backend/app/engines`; use `Decimal` for quantities and currency, normalized conservative string comparisons, and validated result models. Use the existing `VerificationResult` persistence model, storing structured evidence as JSON text without exposing document keys or paths.
- Extract the optional PO and delivery receipt text layers using the existing deterministic parser; check only fields actually present in each document. Compare invoice subtotal to supporting line-item sums (support PDFs have no tax-inclusive totals), line descriptions/quantities/prices/totals across documents, and supplier/buyer names.
- Add a configurable absolute tolerance (default INR 0.01) for monetary and quantity comparisons through settings, with no silent rounding beyond Decimal precision.
- GSTIN check performs deterministic structural format validation and then calls an interface backed solely by a small local synthetic registry; label lookup evidence as simulated. Unknown but structurally valid identifiers are warnings, never represented as a real government verification.
- Read PDF metadata from original in-memory uploaded bytes. Missing/invalid metadata and modified-after-created or creator/producer differences are warnings because metadata is user-editable and toolchain differences are common; these checks are signals, not authenticity proof.
- Set invoice status to `FLAGGED` on any fail, `VERIFIED` only when every check passes, and retain `SUBMITTED` when at least one check warns and none fails. This avoids treating missing evidence or warnings as a clean verification.
- Expose results in invoice detail and explain simulated/local checks. No M2 re-run endpoint is added; upload executes M2 automatically.

## M2 stop condition

Add unit and API tests for every check and boundary/unknown cases; run backend tests, typecheck, lint, frontend production build, and exercise live synthetic upload/list/detail plus the route manifest. Update README and tracker from observed results, save the milestone checkpoint, then stop before M3.


# M3 Plan — Fingerprints, deduplication, and lien registry

## Requirements and scope

Implement only M3 from the product brief: deterministic canonical invoice fingerprints, near-duplicate matching, file-level SHA-256 and perceptual hashes, an offline LocalLedger lien registry, a finance endpoint, lender-facing review/finance UI, and a concurrent double-financing test proving exactly one success for two racing lenders. A repeated active commitment must fail with HTTP 409 and a clear reason. Registry checks reveal only match/no-match and lien state, not invoice content. Do not implement buyer confirmation, offers/risk scoring, audit anchoring, Solidity, Fraud Lab, or demo/seed flows assigned to later milestones.

## Implementation design

- Add a pure `backend/app/engines/fingerprints.py` module. Normalize supplier and buyer identity (tax ID where available, otherwise extracted name) and invoice number by lowercasing and removing punctuation/whitespace; normalize date to ISO, amount to fixed two decimals, and currency to uppercase; join fields in the specified order and compute HMAC-SHA256 with a locally generated, ignored `.env` pepper. Never return the commitment from public invoice or registry responses.
- Calculate MinHash similarity over normalized invoice line-item shingles. Candidate pairs must have equal normalized supplier and buyer identities and amounts within an inclusive 2 percent relative tolerance; report the strongest candidate as “possible duplicate” with a similarity score (threshold 0.75). Compare the first-page rendered PDF with a 64-bit difference hash and retain the existing upload SHA-256. These signals are review evidence, not proof of fraud.
- Keep the existing unique `Fingerprint` commitment table as the first-seen commitment map; identical uploads may refer to that same commitment. Add a separate per-invoice file-fingerprint record for SHA-256 and nullable perceptual hash so the already-created SQLite schema is not altered in place. Missing/unrenderable PDFs retain SHA-256 and report perceptual hash as unavailable.
- Implement `LedgerBackend` and `LocalLedgerBackend` under `backend/app/ledger`. Store one `Financed` lien per HMAC commitment in SQLite and claim it atomically using the existing unique commitment constraint; a conflicting insert returns a stable conflict result. The SQL unique constraint is the cross-request concurrency arbiter. `GET /api/registry/check` returns only whether a commitment matched and its state (or `None`), never invoice fields.
- Add `POST /api/invoices/{invoice_id}/finance` with a bounded lender reference. Allow only `VERIFIED` invoices in M3; atomically persist the lien and `FINANCED` invoice state in one transaction. Return HTTP 409 for an existing `Financed`, `Settled`, or `Disputed` lien and for an ineligible invoice. Authentication/roles are not present in this milestone, so lender references are demo labels, not identities or access control.
- Add a lender queue that shows verification/dedup evidence, permitted invoice fields, and Finance / “Try as Lender B” controls. Explain the local/simulated nature and the absence of authentication; show a conflict response without revealing invoice data from the registry. Update overview/navigation, API route manifest, Makefile local development note, README, tracker, and assumptions to M3.

## Project structure

- `backend/app/engines/fingerprints.py`: normalization, canonical HMAC, MinHash, amount eligibility, and PDF dHash.
- `backend/app/ledger/{backend,local}.py`: ledger interface and SQLite atomic lien implementation.
- `backend/app/api/finance.py`: finance and state-only registry routes; existing invoice routes attach commitments, dedup results, and file hashes at upload.
- `backend/app/models/entities.py`: per-invoice file-fingerprint persistence and state changes without destructive migration of the existing Fingerprint table.
- `backend/tests`: pure engine, API, privacy, and threaded race coverage; `frontend/src`: lender queue and navigation in the existing visual system.

## M3 assumptions and stop condition

M3 may finance only deterministic `VERIFIED` records because no confirmation, offer, or risk workflow exists yet. The prototype remains synthetic-only and unauthenticated. Run backend tests including a two-thread/two-lender race against the SQLite test database, frontend typecheck/lint/build, and live synthetic upload, queue, finance, conflict, and registry-state checks. Update the README and tracker with observed results, save the checkpoint, and stop before M4.


# M4 Plan — Buyer confirmation, risk scorecard, and offers

## Requirements and boundaries

Implement only M4: issue expiring signed buyer-confirmation links; render the linked invoice summary; let a buyer accept or dispute once; on acceptance, compute a transparent deterministic 0–100 trust score using M2 verification results, buyer confirmation, clearly simulated buyer payment history (average days beyond terms, dispute rate, concentration), and a synthetic-history IsolationForest amount-anomaly signal; persist readable reason codes with each contribution; map scores to configurable AUTO_OFFER (75+), REVIEW (50–74), and REJECT (<50) tiers; generate offer terms with 70–90% tier-based advance rate, fee, and expected loss (`PD × LGD × exposure`); show the confirmation, score, evidence, and offer in buyer/lender UI. Keep M5 audit features, M6 Solidity, M7 Fraud Lab, and M8 scripted demo out of scope.

## Implementation design

- Generate a dedicated random confirmation signing secret in ignored `.env`. Signed tokens carry invoice ID, expiry, and one-time nonce; verify with constant-time HMAC comparison, bind the nonce by digest in a separate `confirmation_links` table, enforce expiry and single use, and never persist/return the signing secret. Provide a demo-only link-issuance API for verified invoices and GET/POST confirmation endpoints.
- Store confirmation state in the existing `BuyerConfirmation` table; introduce only new tables for link state and M4 `RiskAssessment`, leaving older SQLite columns untouched. An accepted buyer transition creates a risk assessment and either an `Offer` or explicit rejection; dispute transitions to `DISPUTED`, with no offer. Restrict financing to a persisted eligible `OFFERED` record.
- Implement a pure risk engine with fixed, versioned weights: verification 30, buyer confirmation 25, average days late 15, dispute rate 10, buyer concentration 10, and amount anomaly 10. Normalize observed available dimensions, report coverage, separate confidence from score, and withhold offers below 80% coverage. Fail-closed gates include non-verified invoices, buyer dispute, and required-field gaps. Include factor score, weight, weighted contribution, and human-readable evidence/reason sentence.
- Use fixed local synthetic buyer-history fixtures only; unknown buyers have missing history dimensions, not guessed neutral/positive values. Train a seeded, deterministic IsolationForest on documented synthetic amount history; expose its input dataset label and outlier signal as simulated, never as a real default probability. Map tiers by configurable thresholds (defaults 75 and 50), assign rates 90%/80%/70% for AUTO_OFFER/REVIEW/REJECT, and do not create an offer for REJECT or provisional/insufficient coverage. Fee defaults to 2% of advance amount; model PD defaults to `clamp((100-score)/100 × 20%, 1%, 20%)`, LGD to 60%, and expected loss to PD × LGD × advance exposure. Label all terms synthetic and illustrative.
- Add `/api/invoices/{id}/confirmation-link`, `/api/confirm/{signed_token}` GET/POST, buyer confirmation UI route `/confirm/:signedToken`, supplier link issuance, and lender risk/offer presentation. No email integration, real buyer history, or authentication is added. M3 finance route now accepts only the M4-generated `OFFERED` state; double-lien atomicity remains unchanged.

## Project structure

- `backend/app/services/confirmation_tokens.py`: token issue/verify, expiry, nonce digest, single-use persistence.
- `backend/app/engines/risk.py`: pure deterministic scorecard, seeded synthetic IsolationForest, tiers, fee/PD/LGD/expected loss and reason codes.
- `backend/app/api/confirmations.py` and `backend/app/api/risk.py`: signed buyer routes, link issuance, offer/risk serialization.
- `backend/app/models/entities.py`: new link and risk-assessment tables; reuse buyer confirmation and offer entities.
- `backend/tests`: token manipulation/expiry/replay, accept/dispute transitions, score anchors/coverage, simulated fixture, offer arithmetic and M3 finance regression tests; `frontend/src`: buyer confirmation page and supplier/lender panels.

## M4 assumptions and stop condition

Use a one-time link with a 7-day default expiry; issuance returns the link to the local demo UI instead of sending email. Score weights, synthetic profiles, rate/fee/PD/LGD mappings, and thresholds are prototype assumptions, not a credit model. M3 finance eligibility changes from `VERIFIED` to `OFFERED`, preserving the product's intended sequence. Run all backend tests including old-schema startup compatibility, frontend typecheck/lint/build, and live synthetic confirmation/offer/finance flow; update README/tracker from observed results, save the milestone checkpoint, and stop before M5.


# M5 Plan — Audit trail, Merkle batches, proofs, and auditor UI

## Requirements and boundaries

Implement only M5 from the InvoiceShield brief: append hash-chained AuditEvents for application state changes using `SHA256(prev_hash | payload_hash | type | timestamp)`; batch unanchored event hashes into a deterministic Merkle tree; anchor roots through the local SQLite ledger; expose events, inclusion proofs, full verification, manual anchoring and a demo-only tamper endpoint; add a usable Auditor screen with event timeline, chain hashes, proof verifier and tamper-test action. Keep Solidity/Hardhat, role/JWT access, M6 ledger adapter, Fraud Lab and M8 demo/polish out of scope.

## Implementation design

- Preserve existing `audit_events` and `anchor_batches` records. Add `created_at` and nullable `batch_id` to existing SQLite `audit_events` with an idempotent additive migration. No table is dropped or rebuilt.
- Canonical-JSON encode payloads, hash them, and append per-invoice events in the same SQL transaction as state changes. Event hashes use SHA-256 over the exact delimited fields from the brief. Cover invoice creation/status transition, confirmation-link issuance and buyer decision/offer, and finance/lien claim transitions. Payloads contain metadata and status references, not document contents or secrets.
- Build Merkle leaves from decoded 32-byte event hashes. Duplicate an unpaired last node at each level and hash internal nodes as `SHA256(left_bytes || right_bytes)`. Record batch root, timestamp and local tx reference through `LocalLedgerBackend`; set each batch member's `batch_id` in the same transaction. The local anchor is not a blockchain transaction.
- Provide `GET /api/audit/events?invoice_id=`, `GET /api/audit/proof/{event_id}`, `POST /api/audit/verify`, `POST /api/audit/anchor`, and demo-only `POST /api/audit/tamper-test`. Verify recomputes chains, Merkle roots and local anchor records; proofs include sibling hashes and orientation so clients can reconstruct the root. Tamper test deliberately edits a stored payload hash so verification visibly fails.
- Add a dependency-free periodic batch task to FastAPI lifespan (configurable interval, local default 300 seconds), using the same transactional anchor service as manual batching; stop it cleanly on shutdown. This is the local scheduler required for offline demo mode, not hosted automation.
- Add the auditor route/UI in the existing visual system. Show event type, invoice reference, UTC timestamp, previous/event hashes, batch root/status and proof result with local/synthetic disclosure. Manual anchor, verify and tamper controls have loading/error/success states. Do not show invoice PII or document fields in event metadata.

## Project structure

- `backend/app/services/audit.py`: payload/event hashing, append-only per-invoice chains, Merkle roots/proofs/verification and batching.
- `backend/app/api/audit.py`: event, proof, verify, anchor and demo tamper routes.
- `backend/app/ledger/{backend,local}.py`: local audit-root anchoring beside existing lien methods.
- `backend/app/core/database.py`: idempotent additive migration for timestamps and batch membership.
- `backend/app/main.py` and `backend/app/core/config.py`: lifecycle scheduler and interval setting.
- `backend/tests`: event sequence, Merkle proof/odd node, anchor/verification, tamper detection, state-transition event emission and API coverage; `frontend/src/features/auditor`: audit workspace.

## M5 assumptions and stop condition

Audit chains are per invoice so each can be requested and checked independently. A null `prev_hash` marks the first event. Payloads use compact sorted-key UTF-8 JSON; timestamps are UTC ISO-8601 with microseconds. Merkle leaves are decoded event-hash bytes (not rehashed); internal pairs are SHA-256 of left then right bytes, duplicating the final node on odd levels. Local `AnchorBatch` rows and `tx_ref=local:<root>` are synthetic anchors only. The tamper endpoint is intentionally destructive and only for the offline demo. Run full tests, lint, frontend typecheck/build, isolated tamper tests, and live health/route checks; update README/tracker from observed results, checkpoint M5, and stop before M6.


# M6 Plan — Solidity contracts, Hardhat, and HardhatBackend

## Scope and boundaries

Implement only M6 from the InvoiceShield brief: add Solidity 0.8.x `LienRegistry` and `AuditAnchor`, a local Hardhat node/deployment/test workflow, and a Python `HardhatBackend` implementing the same `LedgerBackend` behavior as `LocalLedgerBackend`. Preserve LocalLedger as the offline default whenever a Hardhat endpoint or deployed contract is unavailable. M7 Fraud Lab and M8 demo/polish remain out of scope.

## Contract and adapter design

`LienRegistry` stores only opaque bytes32 commitments, lender references, and enum state (`None`, `Financed`, `Settled`, `Disputed`); `finance` reverts unless the state is `None`, with settlement/dispute transitions recorded on-chain. `AuditAnchor` stores each Merkle root and anchoring timestamp and emits an event; duplicate roots are rejected. The adapter converts commitment/root hex strings to bytes32, waits for receipts and maps contract reverts/failed receipts to the current stable conflict result. Contract addresses and RPC URL are explicit configuration; no wallet secret or third-party RPC is required for the local Hardhat demo. Keep invoice fields and personal/company details off-chain.

The Hardhat development chain runs locally with a deterministic development-only account. Contract tests cover initial state, one-winner duplicate-finance behavior, state transitions, opaque registry reads, audit-root persistence and duplicate-root rejection. Python adapter tests exercise the same lien interface and audit anchoring behavior on both LocalLedger and Hardhat when the local chain is available. Setup may install pinned development dependencies; runtime works offline after setup. Default backend selection probes Hardhat configuration/connectivity and falls back to LocalLedger rather than failing app startup.

## Files and verification

Add contracts, tests, deployment configuration/script, and Hardhat lockfile under `contracts/`; add the Python adapter and a centralized backend selector; update setup/dev/test targets and `.env.example` with non-secret localhost settings; extend tests to run the shared ledger contract against both backends. Run Hardhat tests/compile, backend pytest/Ruff, frontend typecheck/lint/build, and local API health plus lien race/anchor checks. Update README and TODO with observed results, save the M6 checkpoint, and stop before M7.

## M6 assumptions

Hardhat is a local development chain only, not a production or public network. The development mnemonic/private keys are test-only and never deployed; no real wallet or external RPC credentials are introduced. The adapter requires configured contract addresses for on-chain writes, uses opaque commitment/root bytes32 values, and does not write invoice data to chain. Local SQLite remains the authoritative offline fallback and maintains local audit metadata/proof relationships when chain use is disabled.


# M7 Plan — Synthetic Fraud Lab and results page

## Requirements and boundaries

Implement only M7: generate the six specified synthetic attack classes from a clean synthetic invoice sample, run them through the existing deterministic extraction/verification and fingerprint/dedup logic, calculate precision/recall and a per-attack confusion table, label results as a synthetic set, expose `POST /api/fraudlab/run` and `GET /api/fraudlab/results`, and add the Fraud Lab UI. Do not add real-data ingestion, ML scoring, new financing actions, M8 seed/reset/demo scripts, or final polish.

## Design

Use the existing `TextLayerExtractor`, `VerificationEngine`, PDF metadata reader, canonical fingerprint, amount tolerance, and MinHash shingle comparison. Generate all sample PDFs in a temporary directory from the existing fictional fixtures; mutate only local generated PDFs and discard them after the run. The six attack variants are exact duplicate, changed-number/1–5%-amount near duplicate with re-rendering, inflated invoice amount versus PO, missing delivery receipt, supplier-mismatched forged PO, and later/altered PDF metadata. A clean reference case provides the negative sample for false-positive measurement. Fraud Lab ground truth and detection signals are explicit and deterministic; this synthetic benchmark does not claim real-world fraud accuracy or alter a financing decision.

Persist only the latest complete run as a JSON result in a new `fraudlab_runs` SQLite table (no prior schema/table is rebuilt). The API returns run ID, UTC timestamp, synthetic-set label, aggregate TP/FP/FN/TN and precision/recall, and per-case/per-attack metrics and rule evidence. The UI includes a Run control, loading/error/empty states, precision and recall cards, summary confusion table, per-attack rows, and prominent synthetic-set disclaimer.

## M7 assumptions and stop condition

A clean and six attack cases make a small smoke benchmark, not a statistically meaningful data set. Missing receipts are detected as warnings/insufficient evidence; PDF metadata anomalies are review signals, never forensic proof. Duplicate/near-duplicate detection reuses current M3 fingerprint gates and reports the actual 2% relative amount threshold, so variants beyond that gate may be false negatives. Keep attack records free of uploaded company data and use only fixtures labeled synthetic. Run backend tests, Ruff, frontend typecheck/lint/build, and API run/results checks; update README/TODO from observed outputs, save the M7 checkpoint, and stop before M8.


# M8 Plan — Seed data, double-financing demo, and final polish

## Scope and boundaries

Complete only M8: provide idempotent synthetic demo seeding and targeted reset through `POST /api/demo/seed` and `POST /api/demo/reset`; implement `make seed` and a self-contained `make demo` that proves one lender succeeds and a second lender is rejected with HTTP 409 and prints PASS; add a timed three-minute demo script, an architecture diagram in Mermaid, finish user-visible loading/empty/error handling, update README and trackers, and run the full project verification suite. Do not add real data, paid APIs, authentication infrastructure, or unrequested workflows.

## Implementation design

Reuse the sample PDF generator and existing upload, verification, buyer-confirmation/risk, and finance APIs. Tag only records created by the demo seed in a small `DemoSeed` registry. Seeding is idempotent and creates an offer-ready synthetic record through the same business pipeline. Reset deletes only registered seed records and their encrypted files, removes any associated LocalLedger lien, and detaches cross-record duplicate references; non-seeded user records are preserved. Keep the reset unavailable outside development/test environments and document its local demo scope.

`make demo` runs the live FastAPI routes through `TestClient` against an isolated temporary SQLite database/storage directory and forces the offline LocalLedger path, so it cannot modify the user's existing database or depend on a running chain. The script resets, seeds, claims as Lender A, attempts Lender B, verifies the exact 200/409 outcomes and double-financing explanation, then prints PASS. `make seed` invokes the API seed flow against the configured local database and does not reset existing records.

Review existing frontend pages for explicit loading, empty, action-pending, success, and error states; add only missing states and preserve the existing evidence-first style. Add `docs/ARCHITECTURE.md` with a Mermaid system/data-flow diagram and `docs/DEMO_SCRIPT.md` with a timed three-minute walkthrough. README must cover architecture, run commands, demo/reset effects, simulated-versus-real boundaries, and limitations. Keep `.env` and generated user files out of Git.

## M8 assumptions and stop condition

Only records explicitly registered as synthetic demo seeds are reset; normal uploaded records and their encrypted files remain. Demo reset is restricted to development/test mode. The automated demo uses a temporary database and local ledger even if the user has configured a different backend. Use only generated fictional sample PDFs. Run `make test`, `make lint`, the production frontend build, `make seed`/`make demo` verification in temporary isolated settings, live API/route smoke checks, and a final Git/secrets review; update docs from observed outcomes, save the M8 checkpoint, and stop.


# M9 Plan — India-first invite-only pilot foundations

## Scope and safety boundary

Replace the synthetic-only intake prototype with the foundations for a controlled, India-first pilot, but do not publish or describe the product as production-ready in this milestone. Support varied text-layer and scanned invoice, purchase-order, and delivery-receipt PDFs through a bounded extraction pipeline, using local OCR first and an explicitly disclosed server-side LLM only to propose structured fields when deterministic parsing is insufficient. Treat all model output as untrusted: preserve page/quote evidence, validate returned quotes against extracted page text, mark unsupported or low-evidence values for review, and require an authorized human to confirm fields before deterministic verification, risk scoring, offers, or financing actions. No AI output may make or override a financing decision. “Any PDF format” is not a literal guarantee: encrypted, malformed, oversized, excessive-page, unsupported-language, handwriting-heavy, and unreadable files must fail safely with a reason and review path.

Add user login for the explicitly requested Google-account audience through Supabase Auth, with server-validated sessions, an invitation gate, and explicit tenant and role authorization on every protected API. Isolate organizations and records in the database with row-level access controls; store uploaded PDFs only in private durable object storage and authorize every download. Keep existing deterministic scoring/verification semantics. Do not retry the deferred Supabase database check, use production credentials, send any real invoice to an AI service, or publish until authentication, database isolation, storage, extraction, and operational checks have all passed. Use generated fictional PDFs only for development. The deep security scan remains unavailable on the current plan and is not a substitute for application-level review.

## Implementation approach

Keep the present text-layer extractor as the first low-cost pass. Add page-aware extraction records, then OCR only pages with empty or inadequate text, using a CPU-compatible OCR engine installed in the production container and strict limits on upload bytes, page count, rendering resolution, and processing time. Keep OCR and LLM calls server-side. The currently fetched Manus model catalog lists `gpt-6.1-sol` as supporting strict JSON Schema and ranking top in instruction following and factual accuracy, at USD 2 per million input tokens and USD 10 per million output tokens, but it does not support vision; therefore any model-assisted path must consume bounded text produced by the local parser/OCR, not images. A read-only query of this WebDev project's model endpoint also confirmed that `gpt-6.1-sol` is available; no completion was invoked. Recheck the model at runtime before use and stop if it is no longer available. Include a user-facing disclosure and per-call limits; request user approval for a cost cap before live synthetic integration calls or benchmarks. Do not make live calls during ordinary unit tests.

Validate model JSON against a strict schema, expected data types, India-specific date/currency/GSTIN rules, and exact evidence quotes/page references. Store the source method, page, quote, confidence/review status, and validation errors for every proposed field. Low confidence, conflicting sources, missing evidence, OCR failure, schema failure, or a missing/unavailable model produces a review/unsupported state, never a successful verification. A review UI must let authorized users correct or confirm extracted values while retaining the source evidence and an audit event. Keep financing eligibility and risk outcomes exclusively in the deterministic engines.

Use Supabase Auth with Google as the login provider, after the owner configures the Google provider and the app's allowed redirect URLs in Supabase. Use the browser's PKCE flow and exchange its callback code before establishing a session; Supabase's current Google guide documents the provider credentials and redirect-allow-list setup ([Google OAuth setup](https://supabase.com/docs/guides/auth/social-sign-in/auth-google)). Validate bearer tokens server-side with a maintained JWT library against the project's JWKS and expected issuer/expiry; fail closed if the configured signing mode cannot be verified safely. Supabase documents the JWKS endpoint and warns that JWKS discovery is unavailable for shared-secret signing keys ([JWT verification](https://supabase.com/docs/guides/auth/jwts)). Check invitations and role/organization membership on the server even when the browser has a valid login. Scope database operations to the authorized tenant, use a restricted runtime role without `BYPASSRLS`, and set the validated user's transaction-local claims before queries. Enable RLS on every exposed table, revoke unnecessary grants, and add only the needed grants and per-operation policies; a policy alone does not remove grants, and the service role bypasses RLS ([RLS guidance](https://supabase.com/docs/guides/database/postgres/row-level-security)). Add migrations without touching production data. Keep development and production secrets separate and use the already selected external Supabase projects; the Development DSN was updated but not verified after the user asked to defer its connection check. Do not proceed with database-dependent writes until the user explicitly resumes that check and it succeeds.

Replace deployment dependence on local SQLite and local disk with durable database records and the platform's private object storage for uploaded PDFs; retain only random immutable object keys in the database. Use short-lived signed downloads from an authenticated backend route, do not place private document URLs in browser-visible JSON, and document retention/deletion limits. If the selected service cannot satisfy privacy, ownership, or physical-deletion expectations, stop and request a storage choice rather than falling back to public URLs.

Make a deployable single-container image for the actual FastAPI + React/Vite repository: a pinned Node build stage produces the frontend, a Python runtime stage installs the API and CPU OCR dependencies, and the API serves the built frontend and routes while binding `0.0.0.0:$PORT` (default 3000). Add an unauthenticated readiness endpoint that reports only service readiness, a root `Dockerfile`, an explicit WebDev container deploy contract and verified build output. Database credentials and model secrets remain runtime-only; the browser receives no private keys. Keep the API, static routes, health path, and SPA routing compatible with WebDev's container contract. No migration or production startup path may mutate shared data implicitly.

## Project structure and design

Preserve the existing product UI's restrained, evidence-first visual language; do not introduce a separate redesign. Keep responsibilities in the existing modules: `backend/app/api/` handles authenticated routes and review actions; `backend/app/engines/` owns page-aware extraction, OCR, evidence validation, and the unchanged deterministic verification; `backend/app/core/` owns configuration, database/session authorization, and readiness; `backend/app/services/` owns model invocation, private object storage, invitation/tenant policy, and audit events; `backend/app/models/` owns additive tenant/invitation/extraction records. `frontend/src/` owns Google login, invitation denial, upload/review states, and tenant-aware views. Add committed migrations under the backend's migration directory, deployment files at the repository root, and update README/docs with supported input classes, unsupported outcomes, data flow, cost/disclosure, retention, run/deploy steps, and remaining operational gates. Keep `.env.example` limited to safe placeholders and keep all real credentials out of Git.

## Dependencies and unresolved constraints

The OCR executable and PDF renderer add image-processing and memory costs to a WebDev server with small CPU/memory resources; enforce per-file/page budgets and report timeouts instead of promising universal parsing. The current runtime has no OCR executable/GPU, so local OCR integration can be tested with mocks and generated PDFs here, while the real OCR binary must be confirmed in the production image. The app's current default is SQLite plus local encrypted files, the external PostgreSQL connection remains unverified after the latest secret update, and the app currently has no user identity/tenant boundary; none of these conditions permits public real-data use. Google OAuth provider configuration, representative real-world evaluation documents, privacy/legal review, and the unavailable deep security scan remain explicit pre-launch gates. Checkpoint only completed code changes; do not publish before these gates are resolved.
