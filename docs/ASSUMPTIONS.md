# InvoiceShield Architectural Decisions & Assumptions

## 1. Specification Precedence
- Checked workspace for `InvoiceShield_MVP_v2_Double_Financing.md`: **not present** in repository. Implementation follows the primary user prompt specification.

## 2. Core Decisions (Simplest Option That Works)
- **Database**: SQLAlchemy 2.x with synchronous `sqlite:///./invoiceshield.db` by default (zero external services required). SQLite connections enable `WAL` journal mode, `foreign_keys=ON`, and `busy_timeout=5000` so concurrent requests (e.g., racing lenders in M3) serialize cleanly without `database is locked` errors. Optional PostgreSQL is supported via `DATABASE_URL` and `docker-compose.yml`.
- **Migrations**: Tables are initialized idempotently via `Base.metadata.create_all` at app startup/lifespan for hackathon simplicity rather than requiring manual Alembic migration steps before first run.
- **Auth (`POST /auth/dev-login`)**: Passwordless demo-only endpoint enabled when `DEMO_MODE=true`. Accepts `{ "role": "supplier|buyer|lender|auditor", "account_id": "optional-label" }`. Using optional `account_id` (defaulting to `"default"`) allows simulating multiple lenders (Lender A vs Lender B) and multiple suppliers (Supplier 1 vs Supplier 2) without changing the minimal `{ "role": "..." }` payload.
- **Numeric Precision**: Monetary amounts in the database and canonical fingerprinting are stored as integer minor units (`BigInteger`, e.g., paise/cents = `round(amount * 100)`) to avoid floating-point drift.
- **Audit Timestamps**: `AuditEvent.created_at` is stored as a fixed-format ISO-8601 UTC string (`YYYY-MM-DDTHH:MM:SS.ffffffZ`) so hash recomputation during chain verification is 100% deterministic across SQLite and PostgreSQL.
- **Crypto Defaults**: `.env.example` provides placeholder dev values; `config.py` includes deterministic offline dev defaults when `DEMO_MODE=true` so the app boots with a single command (`make dev` or `uvicorn app.main:app`). Production/non-demo deployments must override `JWT_SECRET`, `MASTER_KEY`, and `FINGERPRINT_PEPPER` via environment variables.
- **Error Envelope**: All API errors (`AppError`, `HTTPException`, Pydantic `RequestValidationError`, and unexpected 500s) return `{ "error": { "code": "...", "message": "...", "details": ... } }`.

## 3. Simulated vs Real Components
- **Real**: PDF text-layer extraction (PyMuPDF), PDF metadata forensics (pypdf/PyMuPDF), envelope encryption (AES-256-GCM), HMAC-SHA256 invoice fingerprinting, TF-IDF cosine similarity, perceptual image hashing (dhash), atomic lien uniqueness enforcement, IsolationForest anomaly detection, SHA-256 hash chaining, Merkle tree proofs & verification, JWT RBAC, signed buyer confirmation tokens.
- **Simulated (labelled `simulated: true` in API responses and docs)**:
  - GSTIN registry lookup (format validated by regex; business status mocked).
  - Buyer payment history (`BuyerHistory` synthetic records).
  - ERP / PO / Delivery Receipt external matching (uses uploaded synthetic PDFs).
  - Risk PD/LGD calibration table (illustrative monotonic mapping, not empirically calibrated).
  - Fraud Lab attack datasets (synthetically generated variants).
