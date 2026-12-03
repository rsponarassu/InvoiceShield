# InvoiceShield Hybrid Architecture

InvoiceShield combines **deterministic underwriting & verification**, **privacy-preserving cross-lender lien locking**, **AES-256-GCM off-chain encrypted storage**, and a **tamper-evident Merkle-anchored audit trail**.

## System Architecture

```mermaid
flowchart TD
    UI["Role Portals (/ui: SME, Lender, Auditor, Admin) & REST API"] --> Auth["JWT RBAC, Signed Tokens & Rate Limiter"]
    UI --> AI["AI / ML Modules (Untrusted / Advisory Only)"]
    UI --> Core["Deterministic Engines"]

    subgraph AI["AI & ML Components (Bounded / Advisory)"]
        Ext["TextLayerExtractor (Default) / PaddleOCR / LLMExtractor"]
        Anom["IsolationForest Anomaly + XGBoost & SHAP (Advisory PD)"]
        Exp["Template + Guarded LLM Narrative"]
        Copilot["AI Shield Copilot (/ai/assist)"]
    end

    subgraph Core["Deterministic Decision & Security Core"]
        Crypto["AES-256-GCM Envelope Encryption + dhash"]
        Verify["3-Way Match, Math, GSTIN + IRN (Simulated), PDF Forensics, Dates"]
        Dedup["HMAC-SHA256 Fingerprint + TF-IDF + Levenshtein"]
        Risk["Hard-Rule + 0-100 Scorecard Engine"]
        Audit["Hash-Chained AuditEvents + Merkle Tree"]
    end

    Crypto --> OffChain["Encrypted Object Store (Local ./storage/*.enc or MinIO/S3)"]
    Core --> DB["SQLite (WAL) / PostgreSQL + pgvector"]
    Dedup --> Ledger["LedgerBackend Interface"]
    Audit --> Ledger

    subgraph Ledger["Pluggable Ledger Backends"]
        Local["LocalLedgerBackend (SQL Atomic UNIQUE)"]
        EVM["EvmLedgerBackend (LienRegistry.sol & AuditAnchor.sol)"]
    end
```

## Cross-Lender Double-Financing Prevention & Audit Sequence

```mermaid
sequenceDiagram
    participant Sup as Supplier
    participant API as InvoiceShield API
    participant Buy as Buyer
    participant LA as Lender A
    participant LB as Lender B
    participant Led as LedgerBackend (Local or EVM)

    Sup->>API: POST /invoices (invoice + PO + delivery receipt)
    API->>API: Envelope-encrypt PDFs off-chain, extract, 3-way verify, HMAC fingerprint
    API->>Led: checkLien(commitment)
    Led-->>API: state = NONE
    API-->>Sup: 201 Created (VERIFIED)

    Sup->>API: POST /invoices/{id}/confirmation-link
    Buy->>API: POST /confirm/{token} (accepted)
    LA->>API: GET /invoices/{id}/offer
    API-->>LA: Trust Score, Tier, Reason Codes (simulated buyer history)

    LA->>API: POST /invoices/{id}/finance
    API->>Led: finance(commitment, hash(lenderA))
    Led-->>API: 200 FINANCED (atomic lock)
    API-->>LA: 200 FINANCED

    LB->>API: POST /invoices/{id}/finance (or Sup2 resubmits same invoice)
    API->>Led: finance(commitment, hash(lenderB))
    Led-->>API: Revert / AlreadyFinancedError
    API-->>LB: 409 ALREADY_FINANCED (lender_ref NOT revealed)

    API->>Led: anchorRoot(batchId, merkleRoot)
```
