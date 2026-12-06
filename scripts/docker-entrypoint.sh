#!/usr/bin/env sh
set -eu

DATA_DIR="${INVOICESHIELD_DATA_DIR:-/app/data}"
mkdir -p "$DATA_DIR/storage/encrypted"

# Generate runtime secrets automatically if not injected by the host platform.
if [ -z "${INVOICESHIELD_WRAPPING_KEY_BASE64:-}" ] || [ -z "${INVOICESHIELD_FINGERPRINT_PEPPER:-}" ] || [ -z "${INVOICESHIELD_CONFIRMATION_SIGNING_SECRET:-}" ]; then
  SECRETS_FILE="$DATA_DIR/.runtime_secrets.env"
  if [ ! -f "$SECRETS_FILE" ]; then
    python - <<'PY' > "$SECRETS_FILE"
import base64, secrets
print(f"INVOICESHIELD_WRAPPING_KEY_BASE64={base64.b64encode(secrets.token_bytes(32)).decode('ascii')}")
print(f"INVOICESHIELD_FINGERPRINT_PEPPER={secrets.token_hex(32)}")
print(f"INVOICESHIELD_CONFIRMATION_SIGNING_SECRET={secrets.token_hex(32)}")
PY
    chmod 600 "$SECRETS_FILE"
  fi
  set -a
  # shellcheck disable=SC1090
  . "$SECRETS_FILE"
  set +a
fi

export DATABASE_URL="${DATABASE_URL:-sqlite:///$DATA_DIR/invoiceshield.db}"
export STORAGE_DIR="${STORAGE_DIR:-$DATA_DIR/storage/encrypted}"
export INVOICESHIELD_FRONTEND_DIST="${INVOICESHIELD_FRONTEND_DIST:-/app/frontend/dist}"

exec uvicorn app.main:app --app-dir /app/backend --host 0.0.0.0 --port "${PORT:-8000}"
