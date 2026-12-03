"""M6 tests: seed, reset, Fraud Lab exact-duplicate 100% detection, and end-to-end demo script."""

from fastapi.testclient import TestClient

from scripts.demo import _run_scenario


def test_seed_reset_and_fraud_lab(client: TestClient) -> None:
    """Fraud Lab detects 100% of exact duplicates on synthetic set and persists run results."""
    reset = client.post("/demo/reset")
    assert reset.status_code == 200

    seed = client.post("/demo/seed")
    assert seed.status_code == 200
    assert seed.json()["seeded"] is True
    assert seed.json()["simulated"] is True

    aud_tok = client.post("/auth/dev-login", json={"role": "auditor"}).json()["access_token"]
    run_resp = client.post("/fraudlab/run", headers={"Authorization": f"Bearer {aud_tok}"})
    assert run_resp.status_code == 200
    body = run_resp.json()
    assert body["simulated"] is True
    assert body["summary"]["dataset_label"] == "synthetic set"
    assert body["summary"]["per_attack_detection"]["exact_duplicate"]["detection_rate"] == 1.0

    fetched = client.get(
        f"/fraudlab/results/{body['run_id']}",
        headers={"Authorization": f"Bearer {aud_tok}"},
    )
    assert fetched.status_code == 200
    assert fetched.json()["run_id"] == body["run_id"]


def test_cli_demo_scenario_passes_all_steps(client: TestClient) -> None:
    """End-to-end CLI demo scenario passes every expectation."""
    assert _run_scenario(client) is True
