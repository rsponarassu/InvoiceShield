import base64
import os
import secrets
from pathlib import Path

ENV_PATH = Path(".env")
SETTING = "INVOICESHIELD_WRAPPING_KEY_BASE64="
PEPPER_SETTING = "INVOICESHIELD_FINGERPRINT_PEPPER="
CONFIRMATION_SETTING = "INVOICESHIELD_CONFIRMATION_SIGNING_SECRET="


def main() -> None:
    existing = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
    additions: list[str] = []
    if not any(line.startswith(SETTING) for line in existing.splitlines()):
        key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        additions.append(f"{SETTING}{key}")
    if not any(line.startswith(PEPPER_SETTING) for line in existing.splitlines()):
        additions.append(f"{PEPPER_SETTING}{secrets.token_hex(32)}")
    if not any(line.startswith(CONFIRMATION_SETTING) for line in existing.splitlines()):
        additions.append(f"{CONFIRMATION_SETTING}{secrets.token_hex(32)}")
    if not additions:
        print("Local encryption, fingerprint, and confirmation secrets already exist in .env.")
        return
    updated = existing.rstrip()
    if updated:
        updated += "\n"
    updated += "\n".join(additions) + "\n"
    descriptor = os.open(ENV_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as env_file:
        env_file.write(updated)
    print("Generated missing local secrets in ignored .env.")


if __name__ == "__main__":
    main()
