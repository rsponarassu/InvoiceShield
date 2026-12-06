from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import get_engine
from app.main import app
from app.services.fraudlab import ATTACKS, run_fraud_lab


@pytest.fixture
def fraudlab_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'fraudlab.db'}")
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        get_engine.cache_clear()
        get_settings.cache_clear()


def test_synthetic_benchmark_covers_all_attacks_and_clean_reference() -> None:
    result = run_fraud_lab()
    assert result["case_count"] == 7
    assert result["label"].startswith("Synthetic set")
    assert [row["attack_type"] for row in result["attack_types"]] == list(ATTACKS)
    assert all(
        (row["cases"], row["tp"], row["fp"], row["fn"], row["tn"], row["detected"])
        == (1, 1, 0, 0, 0, True)
        for row in result["attack_types"]
    )
    assert result["metrics"] == {
        "tp": 6,
        "fp": 0,
        "fn": 0,
        "tn": 1,
        "precision": 1.0,
        "recall": 1.0,
    }
    clean = next(case for case in result["cases"] if case["case_id"] == "clean_reference")
    assert clean["detected"] is False
    assert all(case["detected"] for case in result["cases"] if case["actual_attack"])


def test_fraudlab_api_runs_and_persists_latest_results(fraudlab_client: TestClient) -> None:
    empty = fraudlab_client.get("/api/fraudlab/results")
    assert empty.status_code == 200
    assert empty.json()["has_results"] is False

    run = fraudlab_client.post("/api/fraudlab/run")
    assert run.status_code == 200, run.text
    payload = run.json()
    assert payload["case_count"] == 7
    assert payload["metrics"]["precision"] == 1.0
    assert payload["metrics"]["recall"] == 1.0
    assert len(payload["attack_types"]) == 6
    assert payload["run_id"]

    saved = fraudlab_client.get("/api/fraudlab/results")
    assert saved.status_code == 200
    assert saved.json()["has_results"] is True
    assert saved.json()["run_id"] == payload["run_id"]
    assert saved.json()["label"] == payload["label"]
