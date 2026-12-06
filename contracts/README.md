# InvoiceShield contracts (M6)

Solidity 0.8.28 contracts for an opaque-commitment lien registry and audit Merkle-root anchor. Contract APIs intentionally accept hashes/references rather than invoice fields.

## Install and offline use

From this directory, install the pinned dependencies once (network access may be required for this initial installation):

```sh
npm ci
```

After installation, Hardhat uses the pinned local `solc` dependency, so compilation and tests need no compiler download or external service:

```sh
npm test
npm run compile
```

Start the local JSON-RPC node in one terminal, then deploy in another:

```sh
npm run node
npm run deploy:local
```

The local chain ID is `31337`. Deployment output is printed and written deterministically to `deployments/localhost.json` (overwritten by a subsequent deployment to that local network). Run against a fresh local chain when deterministic addresses are needed.

## Contract semantics

- `LienRegistry.State` values are `None`, `Financed`, `Settled`, and `Disputed` (numeric values 0–3). A commitment can be financed only while `None`; EVM transaction atomicity permits only one competing finance transaction to win. Settlement and dispute each transition a `Financed` lien to their respective terminal state. Re-financing terminal liens is rejected.
- `AuditAnchor.anchor(root)` stores the first block timestamp for a nonzero root. A second anchor for the same root reverts; callers can query the public `anchoredAt(root)` mapping. Duplicate rejection makes retries visible instead of silently masking duplicate batches.

The contracts are a minimal local prototype: they do not implement access control, privacy-preserving commitment generation, transaction submission integrations, or a public-chain deployment policy. No contract interaction is required to run the Python local ledger.
