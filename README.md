# InvoiceShield

**AI-Verified, Tamper-Evident Invoice Financing & Cross-Lender Double-Financing Defense**

> Built for **HACKZ 2026 — Team Axiom** (`FinTech, Fraud & Financial Security`).
> Everything runs **100% offline with one command** and zero paid API keys.

---

## What Problem Does InvoiceShield Solve?

In B2B invoice financing, suppliers and lenders face two major risks:
1. **Double / Multiple Financing Across Lenders:** A dishonest supplier pledges the same invoice (or a slightly tweaked copy) to Lender A and Lender B simultaneously.
2. **Forged / Tampered Paperwork & Editable Logs:** Inflated invoices, missing delivery proofs, edited PDF metadata, or altered database audit logs.

**InvoiceShield** solves both in one unified pipeline:
- **Privacy-Preserving Lien Registry:** Invoices are normalized into an HMAC-SHA256 commitment hash. Lenders only see `NONE | FINANCED | SETTLED | DISPUTED` — never raw invoice documents or competing lender identities. Two racing lenders trigger an atomic lock: one succeeds (`200 OK`), the other is blocked (`409 ALREADY_FINANCED`).
- **Hybrid Audit Trail:** Documents stay **off-chain and AES-256-GCM encrypted** (with per-document wrapped keys). Every state change appends to a **SHA-256 hash chain** batched into **Merkle trees** and anchored on-chain (or in the local SQL ledger).

---

## System Flow

```mermaid
flowchart LR
    A[1. Upload PDFs] --> B[2. Encrypt & Extract]
    B --> C[3. 3-Way Verify & IRN]
    C --> D[4. Dedup & Lien Check]
    D --> E[5. Buyer Confirm Link]
    E --> F[6. Risk Score + ML]
    F --> G[7. Atomic Lien Lock]
    G --> H[8. Merkle Audit Anchor]
```

| Stage | What Happens |
| :--- | :--- |
| **1. Upload & Encrypt** | Supplier uploads Invoice (+ optional PO & Delivery Receipt). Files are encrypted at rest with **AES-256-GCM** envelope encryption and hashed (`SHA-256` + 64-bit visual `dhash`). |
| **2. Extract** | `TextLayerExtractor` parses structured or real-world PDFs offline (`PaddleOCR` & `LLMExtractor` optional fallbacks behind an interface; document text treated as untrusted data). |
| **3. Verify** | Deterministic checks: 3-way PO & Delivery Receipt match (1% tolerance), line-item/tax math, GSTIN regex + simulated e-Invoice IRN lookup, PDF metadata forensics, and date order. |
| **4. Dedup & Registry** | Exact HMAC fingerprint match, near-duplicate check (`TF-IDF` char n-grams + `Levenshtein` edit distance + `dhash`), and `LedgerBackend.check_lien()`. |
| **5. Buyer Confirm** | Signed, time-limited confirmation URL (`GET/POST /confirm/{token}`) lets the buyer accept or dispute the invoice. |
| **6. Score & Explain** | Hard rules check duplicates, existing liens, critical failures, and disputes first. Otherwise a **0–100 deterministic scorecard** combines verification (40), buyer confirmation (20), synthetic buyer history (25), and `IsolationForest` anomaly score (15), alongside advisory `XGBoost + SHAP` feature attributions. |
| **7. Atomic Finance** | Lender A locks the commitment (`NONE -> FINANCED`). Any competing Lender B gets **`409 ALREADY_FINANCED`** without exposing `lender_ref`. |
| **8. Hybrid Audit** | Every event is SHA-256 hash-chained, batched into a Merkle tree (`0x00` leaf / `0x01` node), and anchored on `LocalLedgerBackend` or Solidity `AuditAnchor.sol`. |

---

## Quickstart (One Command, Offline)

### 1. Install Dependencies
```powershell
python -m pip install -r requirements.txt
```
*(Optional: copy `.env.example` to `.env` to customize keys or enable Postgres/EVM/LLM providers. Safe offline defaults work out of the box.)*

### 2. Seed Synthetic Data & Run the 12-Step Demo
```powershell
# Seed organizations, users, synthetic buyer history, IsolationForest & XGBoost models
python -m scripts.seed --reset

# Run the automated end-to-end 12-step verification walkthrough
python -m scripts.demo

# Run the synthetic Fraud Lab benchmark
python -m scripts.fraudlab
```

### 3. Start the Web UI & API Server
```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- **Corporate Dashboard UI:** http://127.0.0.1:8000/ui *(Portal Views, Real SVG Charts, Double-Financing Arena, Audit Merkle Inspector, Fraud Lab, Read-Only AI Assistant)*
- **Interactive Swagger API Docs:** http://127.0.0.1:8000/docs

### 4. Run Tests & Linter
```powershell
python -m pytest -v
python -m ruff check app tests scripts samples
```

---

## Optional: Solidity / EVM Ledger & Docker

### Hardhat Smart Contracts (`contracts/`)
Both `LocalLedgerBackend` and `EvmLedgerBackend` implement the exact same `LedgerBackend` interface and pass the parametrized test suite (`tests/test_m7_ledger_backends.py`).
```powershell
cd contracts
npm install
npx hardhat test
```

### Docker Compose (API + PostgreSQL `pgvector` + MinIO S3)
```powershell
docker compose up --build
```

---

## Tech Stack

| Layer | Implementation |
| :--- | :--- |
| **API & Auth** | Python 3.11+, FastAPI, Pydantic v2, PyJWT (RBAC), `itsdangerous` signed tokens, sliding-window rate limiter |
| **Database & Storage** | SQLAlchemy 2.x (SQLite WAL default; PostgreSQL + `pgvector` optional), `AES-256-GCM` envelope encryption (`LocalObjectStore` / optional `MinIO S3`) |
| **PDF & Extraction** | `PyMuPDF`, `pypdf`, `ReportLab` (synthetic PDFs), `Pillow` (`dhash`), optional `PaddleOCR` & `LLMExtractor` |
| **ML & Explainability** | `scikit-learn` (`IsolationForest`, `TfidfVectorizer`), `XGBoost` + `SHAP` (`TreeExplainer` advisory PD), `joblib` |
| **Ledger / Blockchain** | `LocalLedgerBackend` (SQL `UNIQUE` + transactions) & `EvmLedgerBackend` (`web3.py` + Solidity `LienRegistry.sol` & `AuditAnchor.sol`) |
| **Frontend UI** | Server-rendered Jinja2 corporate light-mode dashboard with live SVG charts, Web Audio feedback, and read-only AI Assistant |

---

## Real vs. Simulated Components

| Real (Cryptographic & Deterministic) | Simulated (Explicitly Marked `simulated: true`) |
| :--- | :--- |
| AES-256-GCM envelope encryption & key wrapping | GSTIN & e-Invoice IRN taxpayer registry lookup |
| HMAC-SHA256 fingerprinting & atomic lien locks | Buyer payment history (`BuyerHistory` synthetic rows) |
| Three-way match, math, date & PDF metadata forensics | ERP PO / Delivery Receipt external system docs |
| TF-IDF cosine similarity, Levenshtein & 64-bit `dhash` | Illustrative PD/LGD calibration table & `XGBoost` training set |
| SHA-256 hash chain, Merkle trees & Solidity contracts | Fraud Lab benchmark (`"synthetic set"`) |

---

## AI Guardrails & Known Limitations
- **AI Never Makes Decisions:** Deterministic rules and the `0–100` scorecard make 100% of `AUTO_OFFER` / `REVIEW` / `REJECT` and state decisions. AI components only extract, score anomalies, compute advisory SHAP explanations, and summarize grounded DB facts (`POST /ai/assist`).
- **Prompt-Injection Defense:** External LLM extraction wraps document text in `<UNTRUSTED_DOCUMENT_TEXT>` tags, validates output strictly against `CanonicalInvoice`, and falls back to `TextLayerExtractor` with low confidence (`<= 0.45`) on any error.
- **Limitations:** Scanned image-only PDFs without a text layer require an external OCR/LLM provider; `DEMO_MODE=true` enables `/auth/dev-login`, `/demo/*`, and `/audit/tamper-test` and must be disabled with rotated secrets before any production deployment.

---

## Project Layout
```text
app/
  api/         REST endpoints (auth, invoices, confirm, registry, audit, documents, fraudlab, ai, demo, ui)
  ai/          Extraction (text-layer/OCR/LLM), IsolationForest anomaly, XGBoost+SHAP, narrative & AI assistant
  core/        Settings, SQLAlchemy DB, JWT RBAC, AES-256-GCM crypto, error envelope, rate limiter
  engines/     Deterministic verification, fingerprinting/dedup, risk scorecard, audit & Merkle engine
  ledger/      LedgerBackend interface, LocalLedgerBackend, EvmLedgerBackend (web3.py)
  models/      SQLAlchemy 2.x ORM models
  schemas/     Pydantic v2 canonical & API schemas
  services/    Workflow orchestration, encrypted object store, confirmation, seed, Fraud Lab
  templates/   Corporate dashboard UI (dashboard.html) & buyer confirmation page (confirm.html)
contracts/     Solidity contracts (LienRegistry.sol, AuditAnchor.sol), Hardhat config & tests
samples/       Synthetic PDF generator (clean + attack variants)
scripts/       CLIs: seed.py, demo.py, fraudlab.py
docs/          ARCHITECTURE.md (Mermaid), ASSUMPTIONS.md, DEMO_SCRIPT.md, API_EXAMPLES.http
tests/         30 pytest tests covering M0–M8 + parametrized Local/EVM ledger suite
```
