from __future__ import annotations

import json
import sys

from fastapi.testclient import TestClient

from app.main import app


def main() -> int:
    with TestClient(app) as client:
        response = client.post("/api/demo/seed")
    if not response.is_success:
        print(f"Demo seed failed (HTTP {response.status_code}): {response.text}", file=sys.stderr)
        return 1
    result = response.json()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
