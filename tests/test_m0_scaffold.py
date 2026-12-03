"""M0 tests: scaffold, health, public config, DB tables, and demo JWT auth."""

from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.schemas.auth import UserRole


def test_health_and_public_config(client: TestClient) -> None:
    """Health endpoint returns ok and config/public shows safe offline defaults."""
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    health = health_resp.json()
    assert health["status"] == "ok"
    assert health["database"] == "ok"
    assert health["demo_mode"] is True

    cfg_resp = client.get("/config/public")
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.json()
    assert cfg["llm_provider"] == "none"
    assert cfg["llm_fallback_active"] is True
    assert cfg["ledger_backend"] == "local"
    assert "buyer_payment_history" in cfg["simulated_components"]


def test_dev_login_all_roles_and_me(client: TestClient) -> None:
    """Every role can obtain a JWT and query /auth/me."""
    for role in UserRole:
        resp = client.post(
            "/auth/dev-login",
            json={"role": role.value, "account_id": f"acct-{role.value}"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["token_type"] == "bearer"
        assert body["user"]["role"] == role.value
        assert body["user"]["account_id"] == f"acct-{role.value}"

        me_resp = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["role"] == role.value


def test_auth_error_envelope_format(client: TestClient) -> None:
    """Unauthorized requests and invalid role payloads use the unified error envelope."""
    unauth = client.get("/auth/me")
    assert unauth.status_code == 401
    err = unauth.json()
    assert err["error"]["code"] == "UNAUTHORIZED"

    bad_role = client.post("/auth/dev-login", json={"role": "superadmin"})
    assert bad_role.status_code == 422
    assert bad_role.json()["error"]["code"] == "VALIDATION_ERROR"


def test_database_tables_initialized(test_db_session: Session) -> None:
    """All domain tables from M0 are created cleanly in SQLite."""
    inspector = inspect(test_db_session.get_bind())
    table_names = set(inspector.get_table_names())
    expected = {
        "organizations",
        "users",
        "invoices",
        "invoice_line_items",
        "documents",
        "verification_results",
        "buyer_confirmations",
        "offers",
        "buyer_histories",
        "liens",
        "audit_events",
        "anchor_batches",
        "fraud_lab_runs",
    }
    assert expected.issubset(table_names)
