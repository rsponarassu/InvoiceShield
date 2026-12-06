PYTHON := .venv/bin/python
PIP := .venv/bin/pip
PNPM := pnpm

.PHONY: setup dev test lint samples seed demo hardhat-install hardhat-test hardhat-compile hardhat-node hardhat-deploy

setup:
	python3 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -e 'backend[dev]'
	$(PYTHON) backend/scripts/ensure_local_key.py
	$(PNPM) --dir frontend install --frozen-lockfile
	cd contracts && npm ci

# M3 runs the local SQLite lien registry in the API; no external ledger process is required.
dev:
	bash scripts/dev.sh

test:
	cd contracts && HARDHAT_DISABLE_TELEMETRY_PROMPT=true npm test
	$(PYTHON) -m pytest backend/tests
	$(PNPM) --dir frontend typecheck

lint:
	$(PYTHON) -m ruff check backend
	$(PNPM) --dir frontend lint

samples:
	$(PYTHON) backend/scripts/generate_samples.py

seed:
	$(PYTHON) backend/scripts/seed_demo.py

demo:
	$(PYTHON) backend/scripts/run_demo.py

# Optional local EVM workflow. The ordinary runtime still falls back to LocalLedger.
hardhat-install:
	cd contracts && npm ci

hardhat-test:
	cd contracts && HARDHAT_DISABLE_TELEMETRY_PROMPT=true npm test

hardhat-compile:
	cd contracts && npm run compile

hardhat-node:
	cd contracts && npm run node

hardhat-deploy:
	cd contracts && npm run deploy:local
