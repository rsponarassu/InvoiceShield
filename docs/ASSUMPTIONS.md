

## M5 decisions

- Audit chains are per invoice, allowing independent sequence verification. The first event has a null previous hash. Canonical event payloads use compact sorted-key UTF-8 JSON; event timestamps are UTC ISO-8601 with microseconds. The event digest follows the source brief's SHA-256 concatenation of `prev_hash | payload_hash | type | timestamp`.
- Merkle leaves are decoded 32-byte event hashes; parent hashes are SHA-256 of left bytes followed by right bytes. Odd levels duplicate their final hash. Proofs include sibling orientation so clients can independently reconstruct the root.
- M0 created placeholder audit tables without timestamps/batch membership. M5 uses an idempotent additive SQLite schema upgrade and does not drop/rebuild any table or change unrelated M0–M4 columns. Existing null-timestamp audit rows, if any, are reported as unverifiable.
- Local anchors are durable SQLite `AnchorBatch` records with synthetic `local:<root>` references; they do not claim public-chain or Solidity finality. Manual batching and a dependency-free FastAPI lifespan task share one service; the task defaults to a 300-second interval and stops with the API.
- The demo tamper endpoint deliberately changes a stored event payload hash so chain/proof checks fail. It is destructive and intended only for the offline synthetic prototype. Audit payloads do not contain files, extracted invoice fields, signed tokens, or secret values.


## M6 decisions

- The EVM implementation is a local Hardhat development chain; synthetic deterministic accounts are development-only. No public RPC, real wallet, or production deployment is part of M6.
- The LienRegistry receives only opaque bytes32 commitments and bounded lender references; invoices, company names, tax IDs, amounts, and documents remain off-chain. Financing is allowed only from `None`; existing liens cannot be overwritten, and settlement/dispute transitions remain explicit.
- AuditAnchor records opaque Merkle roots and block timestamps, rejects duplicate roots, and returns the local transaction hash. SQLite retains the proof membership and batch metadata needed by the auditor screen.
- LocalLedger remains default and operational without a node. Hardhat selection requires a reachable local RPC and configured deployed addresses; unavailable Hardhat configuration safely falls back to LocalLedger. Development/test chain keys are not production secrets and must never be represented as real custody.


## M7 decisions

- The Fraud Lab runs only generated sample PDFs in a temporary directory and persists the resulting JSON metrics, not the attack documents. The benchmark has one clean negative and six attack cases, so its precision/recall are illustrative synthetic-set measures, not predictive performance claims.
- Detection labels combine deterministic M2 verification outcomes with the existing M3 exact/near-duplicate rules. A missing receipt is a warning signal, and PDF metadata changes are inconclusive review evidence rather than proof of fraud.
- Near-duplicate matching retains the existing same-party, MinHash >=0.75 and 2% relative amount gate. The brief's 1–5% mutation interval is sampled within that range; larger deltas may correctly be counted as misses under the current rule.
- The endpoint is a local demonstration tool, has no authentication, and cannot change invoice state or initiate/block financing. Synthetic fixtures only; no real personal or company data is accepted or required.


## M8 decisions

- The seed API creates one uniquely numbered, synthetic, offer-ready invoice by using the existing upload, deterministic verification, one-time buyer acceptance, and risk/offer flow. A dedicated registry marks only this invoice as a demo seed; repeated seed requests return the existing record rather than adding duplicates.
- Demo reset removes only records listed in that seed registry, plus their encrypted files and LocalLedger lien; it preserves other invoices. Existing audit events are retained and detached from the removed invoice rather than silently deleting hash history. Reset is limited to development/test environments and is unsupported when the selected ledger is Hardhat because on-chain state cannot be erased safely.
- `make demo` uses a temporary database and encrypted-storage directory and forces LocalLedger, so the end-to-end proof cannot overwrite the user's local database or depend on a running chain. `make seed` uses the configured local database and does not reset unrelated data.
- Only generated synthetic PDFs are used. Demo endpoints remain unauthenticated and are for the local prototype; they are not safe for exposure as production administration endpoints.
