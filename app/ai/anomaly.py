"""IsolationForest anomaly detector trained on synthetic supplier-buyer history."""

from __future__ import annotations

import math
from datetime import date
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from app.core.config import Settings, get_settings
from app.schemas.invoice import CanonicalInvoice


def extract_anomaly_features(
    *,
    amount: float,
    invoice_date: str,
    due_date: str,
    line_count: int,
    avg_history_amount: float | None,
) -> list[float]:
    """Build 4 numeric features: [amount, days_to_due, line_count, amount_to_history_ratio]."""
    try:
        inv_dt = date.fromisoformat(invoice_date)
        due_dt = date.fromisoformat(due_date)
        days_to_due = max(1, (due_dt - inv_dt).days)
    except ValueError:
        days_to_due = 30

    baseline = avg_history_amount if avg_history_amount and avg_history_amount > 0 else amount
    ratio = amount / max(baseline, 1.0)
    return [float(amount), float(days_to_due), float(max(1, line_count)), float(ratio)]


def generate_synthetic_training_data(n_samples: int = 300, seed: int = 42) -> np.ndarray:
    """Generate synthetic normal B2B invoice feature matrix for offline model training."""
    rng = np.random.default_rng(seed)
    amounts = rng.lognormal(mean=10.2, sigma=0.65, size=n_samples)  # ~10k - 80k
    days_to_due = rng.integers(15, 65, size=n_samples).astype(float)
    line_counts = rng.integers(1, 9, size=n_samples).astype(float)
    ratios = np.clip(rng.normal(loc=1.0, scale=0.22, size=n_samples), 0.3, 2.2)
    return np.column_stack([amounts, days_to_due, line_counts, ratios])


class AnomalyDetector:
    """Wrapper around scikit-learn IsolationForest returning normalized score in [0, 1]."""

    def __init__(self, model: IsolationForest) -> None:
        self.model = model

    @classmethod
    def train_synthetic(cls, seed: int = 42) -> AnomalyDetector:
        """Train an IsolationForest on synthetic normal supplier-buyer invoice history."""
        x_train = generate_synthetic_training_data(n_samples=350, seed=seed)
        model = IsolationForest(
            n_estimators=100,
            contamination=0.05,
            random_state=seed,
        )
        model.fit(x_train)
        return cls(model=model)

    @classmethod
    def train_from_records(
        cls,
        records: list[list[float]],
        seed: int = 42,
    ) -> AnomalyDetector:
        """Train on synthetic baseline augmented with observed non-anomalous DB records."""
        base = generate_synthetic_training_data(n_samples=300, seed=seed)
        x_train = np.vstack([base, np.array(records, dtype=float)]) if records else base
        model = IsolationForest(
            n_estimators=100,
            contamination=0.05,
            random_state=seed,
        )
        model.fit(x_train)
        return cls(model=model)

    def save(self, model_path: Path) -> None:
        """Persist trained IsolationForest via joblib."""
        model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.model, model_path)

    @classmethod
    def load_or_train(cls, settings: Settings | None = None) -> AnomalyDetector:
        """Load persisted model from disk, or train & persist synthetic baseline if absent."""
        cfg = settings or get_settings()
        if cfg.model_path.exists():
            try:
                loaded = joblib.load(cfg.model_path)
                if isinstance(loaded, IsolationForest):
                    return cls(model=loaded)
            except Exception:
                pass
        detector = cls.train_synthetic()
        detector.save(cfg.model_path)
        return detector

    def score(
        self,
        invoice: CanonicalInvoice,
        *,
        avg_history_amount: float | None = None,
    ) -> float:
        """Return anomaly score in [0.0, 1.0] where higher means more anomalous."""
        feats = extract_anomaly_features(
            amount=invoice.total,
            invoice_date=invoice.invoice_date,
            due_date=invoice.due_date,
            line_count=len(invoice.line_items),
            avg_history_amount=avg_history_amount,
        )
        raw_df = float(self.model.decision_function(np.array([feats], dtype=float))[0])
        # decision_function > 0 for inliers (~0.0 to 0.25), < 0 for outliers (~-0.3 to 0.0)
        # Smooth logistic mapping centered at 0.02 so typical clean invoices score ~0.05 - 0.25
        prob_anomaly = 1.0 / (1.0 + math.exp(12.0 * (raw_df + 0.04)))
        return round(float(max(0.0, min(1.0, prob_anomaly))), 4)
