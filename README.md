<div align="center">

# 🛡️ InvoiceShield

**Accountable, Offline-First Invoice Financing Controls & Double-Financing Prevention**

[![CI](https://img.shields.io/badge/CI-Ruff%20%7C%20Pytest%20%7C%20Vite-167a63?style=for-the-badge)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-1d3557?style=for-the-badge&logo=python&logoColor=white)](backend/pyproject.toml)
[![React](https://img.shields.io/badge/React-18%20%2B%20TypeScript-0f172a?style=for-the-badge&logo=react&logoColor=61dafb)](frontend/package.json)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST%20%2B%20SPA-009688?style=for-the-badge&logo=fastapi&logoColor=white)](backend/app/main.py)
[![Docker](https://img.shields.io/badge/Docker-Deployment%20Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](Dockerfile)

*Encrypt synthetic invoices at rest, verify 3-way PO/receipt consistency, collect 7-day HMAC-signed buyer confirmations, score risk transparently, block duplicate cross-lender liens atomically, and anchor tamper-evident Merkle audit trails.*

<img src="frontend/public/media/hero-shield.jpg" alt="InvoiceShield Cryptographic Control Room" width="760" />

</div>

---

## ✨ Why InvoiceShield?

Invoice factoring and supply-chain financing suffer from three structural failure modes: **forged or inflated paperwork**, **silent buyer disputes**, and **double-financing** (pledging the same invoice across multiple lenders simultaneously).

**InvoiceShield** demonstrates an end-to-end, cryptographically auditable control plane where:
1. **Documents stay encrypted at rest** (`AES-256-GCM` with a unique per-document data key).
2. **Every check is deterministic and inspectable** (3-way match, line-item arithmetic, GSTIN format checks, PDF metadata signals, and multi-script `PyMuPDF` + `Tesseract` OCR fallback).
3. **Cross-lender privacy is preserved** — the lien registry stores only an opaque `HMAC-SHA256` canonical invoice commitment (`matched` + `state`), never exposing invoice content across competing lenders.
4. **Double financing is blocked atomically** — concurrent lender requests race safely and the second claim is rejected with `HTTP 409`.
5. **Every state transition leaves a verifiable proof** — per-invoice `SHA-256` hash chains roll up into binary Merkle tree batches with inclusion proof verification.

> [!WARNING]
> **Prototype & Synthetic Data Notice:** InvoiceShield is an offline-first engineering prototype designed for **synthetic demonstration documents only**. GSTIN lookups, buyer payment history, risk scoring inputs, and Fraud Lab suites are simulated locally. It has no user authentication and must not be used for real personal/company data or production underwriting.

---

## 🎯 Core Capabilities & Architecture

```mermaid
flowchart LR
  subgraph UI["React 18 + Vite Control Room"]
    Views["Overview · Supplier Intake · Buyer Link · Lender Queue · Audit Trail · Fraud Lab"]
  end

  subgraph API["FastAPI Service & Deterministic Engines"]
    Ingest["PDF Intake & AES-256-GCM Vault"]
    Extract["Text-Layer + PyMuPDF/OCR Extractor (EN / HI / TA)"]
    Verify["5-Check Deterministic Verifier"]
    Dedup["HMAC-SHA256 Commitment + MinHash + dHash"]
    Confirm["7-Day Signed One-Time Buyer Token"]
    Risk["invoiceshield-risk-v1 + IsolationForest"]
    Audit["SHA-256 Hash Chain + Binary Merkle Proofs"]
  end

  subgraph Storage["Local Persistence / Optional EVM"]
    SQLite[("SQLite Database\nInvoices · Liens · Audit · Offers")]
    Vault[("Encrypted PDF Vault\nstorage/encrypted/*.enc")]
    Hardhat["Optional Local Hardhat EVM\nLienRegistry.sol · AuditAnchor.sol"]
  end

  UI -->|"/api/* JSON & Multipart"| Ingest
  Ingest --> Extract --> Verify --> Dedup
  Verify --> Confirm --> Risk
  Ingest --> Vault
  Dedup --> SQLite
  Risk --> SQLite
  Audit --> SQLite
  Audit -. "optional local node" .-> Hardhat
```

### Module Breakdown

| Stage | Capability | Key Implementation |
| :--- | :--- | :--- |
| **Intake & Vault** | Validates `.pdf` headers & 10 MiB limit; encrypts each file with `AES-256-GCM` using a random per-document DEK wrapped by a local key. | [`invoices.py`](backend/app/api/invoices.py), [`encrypted_storage.py`](backend/app/services/encrypted_storage.py) |
| **Extraction & OCR** | Extracts invoice fields & line items via `pdfplumber` text-layer parsing with automatic `PyMuPDF` + `pytesseract` OCR fallback (English, Hindi, Tamil). | [`extractor.py`](backend/app/engines/extractor.py), [`pdf_text.py`](backend/app/engines/pdf_text.py) |
| **5-Check Verification** | Evaluates 3-way match (Invoice ↔ PO ↔ Delivery Receipt), line/subtotal/tax arithmetic, GSTIN syntax + simulated registry, and PDF producer/date metadata. | [`verifier.py`](backend/app/engines/verifier.py) |
| **Deduplication & Privacy** | Computes canonical `HMAC-SHA256` commitments, exact file `SHA-256`, 64-bit first-page dHash, and MinHash line-item similarity (`>= 0.75` within `2%` amount delta). | [`fingerprints.py`](backend/app/engines/fingerprints.py), [`deduplication.py`](backend/app/services/deduplication.py) |
| **Buyer Confirmation & Risk** | Issues 7-day single-use HMAC tokens. Acceptance triggers transparent `invoiceshield-risk-v1` scoring (weighted dimensions + `IsolationForest` outlier detection). | [`confirmations.py`](backend/app/api/confirmations.py), [`risk.py`](backend/app/engines/risk.py) |
| **Atomic Lien Registry** | Claims liens atomically in SQLite (`LocalLedgerBackend`) or Solidity `LienRegistry.sol` (`HardhatBackend`), rejecting duplicate/racing claims with `HTTP 409`. | [`finance.py`](backend/app/api/finance.py), [`LienRegistry.sol`](contracts/contracts/LienRegistry.sol) |
| **Merkle Audit Trail** | Chains per-invoice events with `SHA-256`, groups unanchored leaves into binary Merkle trees, exposes `GET /api/audit/proof/{event_id}`, and detects tampering. | [`audit.py`](backend/app/services/audit.py), [`AuditAnchor.sol`](contracts/contracts/AuditAnchor.sol) |
| **Synthetic Fraud Lab** | Generates 1 clean baseline + 6 adversarial PDFs in temporary storage, evaluates precision/recall/confusion counts, and discards temp artifacts. | [`fraudlab.py`](backend/app/services/fraudlab.py) |

---

## 🖥️ Redesigned Control Room UI/UX

The React + TypeScript frontend ([`frontend/src/`](frontend/src)) has been engineered as an interactive, offline-first financial control room:

- **Multi-Theme System**: Switch seamlessly between **Emerald Light**, **Obsidian Dark**, and **Midnight Slate** (`localStorage` persisted, smooth CSS variable transitions).
- **Dashboard Shifting & Responsive Layout**: Collapsible desktop sidebar, slide-over mobile drawer, and live **Grid / Split / Compact** dashboard layout switcher with staggered animations.
- **Interactive Data Visualizations**: Custom SVG/CSS charts including an animated **Invoice Lifecycle Donut Chart**, **Exposure vs. 90% Advance Capacity Bar Chart**, **0–100 Trust Score Radial Gauge**, **6-Dimension Risk Breakdown Bars**, **Fraud Confusion Matrix**, and **Hash-Chain Timeline Visualizer**.
- **Media & Offline Walkthroughs**: Bespoke illustrations ([`hero-shield.jpg`](frontend/public/media/hero-shield.jpg), [`merkle-vault.jpg`](frontend/public/media/merkle-vault.jpg), [`fraud-radar.jpg`](frontend/public/media/fraud-radar.jpg)) plus embedded local MP4 pipeline walkthroughs ([`pipeline-walkthrough.mp4`](frontend/public/media/pipeline-walkthrough.mp4), [`fraud-shield-demo.mp4`](frontend/public/media/fraud-shield-demo.mp4)) with a custom theater modal.
- **Live Notification Bar & Web Audio SFX**: Persistent live event ticker, auto-dismissing toast alerts, expandable notification drawer, and synthesized Web Audio API feedback with a mute toggle (`SFX On` / `Muted`).
- **Load & Loader Animations**: Branded shield-pulse boot splash, shimmering route skeletons, and multi-stage pipeline step loaders during PDF encryption and Fraud Lab evaluation.

<div align="center">
<table>
  <tr>
    <td align="center"><img src="frontend/public/media/merkle-vault.jpg" alt="Merkle Vault" width="360" /><br/><sub><b>Encrypted Vault & Merkle Anchoring</b></sub></td>
    <td align="center"><img src="frontend/public/media/fraud-radar.jpg" alt="Fraud Radar" width="360" /><br/><sub><b>Synthetic Fraud Detection Radar</b></sub></td>
  </tr>
</table>
</div>

---

## 🗂️ Repository Structure

```text
InvoiceShield/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers (invoices, confirmations, finance, audit, fraudlab, demo, health)
│   │   ├── core/           # Pydantic Settings & SQLite/SQLAlchemy session + migrations
│   │   ├── engines/        # Extractor, PyMuPDF+OCR reader, 5-check verifier, fingerprints, risk engine
│   │   ├── ledger/         # LocalLedgerBackend (SQLite) & HardhatBackend (Web3 EVM)
│   │   ├── models/         # SQLAlchemy ORM models
│   │   └── services/       # AES-256-GCM vault, Merkle audit, deduplication, token signing, Fraud Lab
│   ├── scripts/            # Secret generator, sample PDF generator, demo seed & E2E walkthrough
│   ├── tests/              # Pytest suite (unit + integration + concurrency race tests)
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── public/media/       # Local PNG/JPG illustrations & H.264 MP4 walkthrough videos
│   ├── src/
│   │   ├── components/     # Charts, Icons, Loaders, MediaShowcase, NotificationBar
│   │   ├── context/        # AppExperienceContext (themes, layout shift, notifications, SFX)
│   │   ├── features/       # Overview, SupplierInvoices, BuyerConfirmation, LenderQueue, Auditor, FraudLab
│   │   └── utils/          # Web Audio API sound effects synthesizer
│   ├── package.json
│   └── vite.config.ts
├── contracts/              # Optional Solidity 0.8.28 Hardhat contracts (LienRegistry, AuditAnchor)
├── docs/                   # Architecture diagram, assumptions, demo script, OCR benchmark
├── scripts/                # Dev runner & Docker production entrypoint
├── .github/workflows/      # GitHub Actions CI pipeline
├── Dockerfile              # Multi-stage Node + Python + Tesseract production image
├── docker-compose.yml      # One-command container orchestration with persistent /app/data volume
├── render.yaml             # Render Blueprint for single-service cloud deployment
└── Makefile
```

---

## 🚀 Quick Start (Local Development)

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and **pnpm** (or `npm`)
- *(Optional)* **Tesseract OCR** (`tesseract-ocr` + `eng`/`hin`/`tam` language packs) for scanned PDFs
- *(Optional)* **Hardhat** (`contracts/`) if exercising local EVM smart contracts instead of the default SQLite ledger

### 1. Setup & Generate Local Secrets

```bash
# Clone the repository
git clone https://github.com/rsponarassu/InvoiceShield.git
cd InvoiceShield

# Install dependencies and generate ignored .env secrets
make setup
```

<details>
<summary>Windows / Manual setup steps (without GNU Make)</summary>

```powershell
# 1. Create Python virtual environment and install backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e "backend[dev]"

# 2. Generate random AES wrapping key, HMAC pepper, and confirmation secret into .env
python backend/scripts/ensure_local_key.py

# 3. Install frontend dependencies
cd frontend
pnpm install --frozen-lockfile --pm-on-fail=ignore
cd ..
```

</details>

### 2. Run Backend & Frontend

```bash
# Unix / macOS / WSL
make dev
```

Or run in two terminals (cross-platform):

```bash
# Terminal 1 — FastAPI backend (http://127.0.0.1:8000)
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000

# Terminal 2 — Vite dev server (http://127.0.0.1:3000)
npm --prefix frontend run dev -- --host 127.0.0.1 --port 3000
```

Open **http://127.0.0.1:3000/** and click **Load synthetic demo** on the Overview banner to seed an offer-ready invoice immediately, or upload sample PDFs generated via `python backend/scripts/generate_samples.py`.

---

## 🐳 Production & Cloud Deployment

In production mode, FastAPI automatically serves the compiled React SPA (`frontend/dist`) alongside `/api/*` endpoints from a single port (`$PORT`, default `8000`) with configurable CORS (`INVOICESHIELD_CORS_ORIGINS`).

### Option A: Docker Compose (Recommended)

```bash
docker compose up --build -d
```

- Serves both the UI and API at **http://localhost:8000**.
- Persists SQLite state, encrypted `.enc` PDFs, and auto-generated secrets inside the `invoiceshield_data` volume (`/app/data`).

### Option B: Standard Docker Build

```bash
docker build -t invoiceshield:latest .
docker run -d -p 8000:8000 -v invoiceshield_data:/app/data --name invoiceshield invoiceshield:latest
```

### Option C: One-Click Render Blueprint

This repository includes [`render.yaml`](render.yaml) configured with `runtime: docker`, `/api/health` healthchecks, and automatic cryptographic secret generation (`generateValue: true`) for `INVOICESHIELD_WRAPPING_KEY_BASE64`, `INVOICESHIELD_FINGERPRINT_PEPPER`, and `INVOICESHIELD_CONFIRMATION_SIGNING_SECRET`.

---

## 🔌 REST API & UI Routes Reference

### Frontend Routes
- `/` — Control Room Overview (KPIs, charts, layout shifter, video walkthrough, demo seed/reset)
- `/suppliers` & `/suppliers/:invoiceId` — Encrypted PDF intake, line items, 5-check verification evidence, confirmation link issuance
- `/confirm/:signedToken` — One-time 7-day signed buyer acceptance / dispute screen
- `/lenders` — Eligible queue, Trust Score radial gauge, duplicate signals, atomic lien claim (`Lender A` vs `Lender B`)
- `/audit` — Hash-chain visualizer, Merkle batch anchoring, chain verification, inclusion proof verifier, tamper simulation
- `/fraudlab` — 7-case adversarial evaluation, confusion matrix, precision/recall metrics

### Backend Endpoints (`/api`)
| Method & Path | Purpose |
| :--- | :--- |
| `GET /api/health` | Service liveness probe |
| `POST /api/invoices` | Upload & AES-256-GCM encrypt invoice + optional PO/receipt; extract & verify |
| `GET /api/invoices` & `GET /api/invoices/{id}` | List invoices (newest first) or retrieve full verification/risk/document metadata |
| `POST /api/invoices/{id}/confirmation-link` | Issue 7-day HMAC-signed single-use buyer confirmation link |
| `GET` / `POST /api/confirm/{token}` | Inspect summary or record `accept` / `dispute` decision & score risk |
| `GET /api/lenders/queue` | List `OFFERED` and `FINANCED` synthetic invoices |
| `POST /api/invoices/{id}/finance` | Atomically claim lien (`HTTP 200`) or reject double-finance (`HTTP 409`) |
| `GET /api/registry/check?commitment=...` | Privacy-preserving registry lookup returning `{ matched, state }` only |
| `GET /api/audit/events` | List hash-chained audit events & anchor references |
| `POST /api/audit/anchor` & `POST /api/audit/verify` | Batch pending events into a Merkle root or verify full chain + roots |
| `GET /api/audit/proof/{event_id}` | Compute & verify Merkle inclusion proof for an anchored event |
| `POST /api/audit/tamper-test` | Demo-only mutation to verify tamper detection |
| `POST /api/fraudlab/run` & `GET /api/fraudlab/results` | Execute or retrieve latest synthetic Fraud Lab run |
| `POST /api/demo/seed` & `POST /api/demo/reset` | Idempotently seed or remove the registered synthetic demo record (`development`/`test`) |

---

## 🧪 Testing & Quality Checks

```bash
# Backend linting & tests
ruff check backend
pytest backend/tests -v

# Frontend typecheck, ESLint, and production build
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build

# Automated double-financing API walkthrough (uses isolated temp DB & storage)
python backend/scripts/run_demo.py
```

---

## 📄 Additional Documentation
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — Component boundaries and decision data flows
- [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md) — Recorded prototype assumptions & model thresholds
- [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) — 3-minute guided demonstration script
- [`docs/ocr_benchmark_english_hindi_tamil_2026-12-05.md`](docs/ocr_benchmark_english_hindi_tamil_2026-12-05.md) — Multilingual extraction benchmark notes
