# InvoiceShield architecture

InvoiceShield is an offline-first local prototype. The React application calls a FastAPI service; business decisions are made by deterministic Python engines, and persistent application records are stored in local SQLite. Uploaded PDFs are encrypted at rest in the local storage directory. No hosted API or paid model is required at runtime.

```mermaid
flowchart LR
  subgraph Client[Local browser]
    UI[React 18 + Vite\nSupplier · Buyer · Lender · Auditor · Fraud Lab]
  end

  subgraph API[FastAPI application]
    Routes[REST API\nInvoices · Confirmations · Finance · Audit · Fraud Lab · Demo]
    Extract[Text-layer extraction]
    Verify[Deterministic verification\nPO/receipt · arithmetic · GSTIN format · PDF metadata]
    Fingerprint[HMAC fingerprint + duplicate gates]
    Risk[Deterministic risk score + illustrative offer]
    Audit[Hash chain + Merkle batching/proofs]
    Seed[Demo seed/reset\nregistered synthetic fixture only]
  end

  subgraph LocalData[Local persistent state]
    DB[(SQLite\nInvoices · results · liens · audit · offers)]
    Files[(AES-256-GCM encrypted PDFs)]
    Ledger[LocalLedger\nSQLite lien state + local anchor records]
  end

  subgraph Optional[Optional local development only]
    Hardhat[Hardhat contracts\nLienRegistry + AuditAnchor]
  end

  subgraph Demo[Reproducible M8 demo]
    Script[make demo / TestClient]
    Temp[(Temporary SQLite + encrypted storage)]
  end

  UI -->|relative /api requests| Routes
  Routes --> Extract --> Verify
  Verify --> Fingerprint
  Verify --> Risk
  Routes --> Audit
  Routes --> Seed
  Routes --> DB
  Routes --> Files
  Fingerprint --> DB
  Risk --> DB
  Audit --> DB
  Audit --> Ledger
  Routes --> Ledger
  Ledger -. configured local node .-> Hardhat
  Script -->|same REST endpoints| Routes
  Script --> Temp
```

## Decision and data boundaries

Invoice extraction reads the PDF text layer. Verification, fingerprinting, risk scores, tiering, and financing eligibility use deterministic rules. Buyer history and score-model inputs are synthetic. The Fraud Lab generates attack PDFs in temporary storage, evaluates them with existing deterministic rules, persists only the result JSON, and deletes those generated PDFs after each run.

The default ledger is SQLite `LocalLedger`. Optional Hardhat contracts are a local development path; they store opaque commitments and roots, not invoices or PDF content. Local Merkle anchors are synthetic local records and are not public-chain proofs. The M8 automated demo forces LocalLedger and uses temporary files/database so it cannot touch the developer's normal app records.

The prototype has no authentication or production access controls. All test/demo identities and company names are fictional. Do not upload real personal or company data or expose the app as a production financing service. See [`ASSUMPTIONS.md`](ASSUMPTIONS.md) and the repository README for limitations and operating steps.
