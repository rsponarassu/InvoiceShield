"""Advisory XGBoost credit-risk model with SHAP TreeExplainer attributions.

Strictly advisory and trained on synthetic buyer payment history (simulated=True).
Deterministic scorecard rules still make 100% of financing decisions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import shap
from xgboost import XGBClassifier

from app.core.config import Settings, get_settings
from app.engines.risk import BuyerHistoryMetrics
from app.schemas.invoice import CanonicalInvoice

FEATURE_NAMES = (
    "avg_days_beyond_terms",
    "dispute_rate",
    "buyer_concentration",
    "amount_to_history_ratio",
    "days_to_due",
)


@dataclass(frozen=True)
class ShapAttribution:
    """Single feature attribution computed by SHAP TreeExplainer."""

    feature: str
    value: float
    shap_value: float


@dataclass(frozen=True)
class AdvisoryRiskResult:
    """Advisory XGBoost probability of default and SHAP feature breakdown."""

    advisory_pd: float
    base_value: float
    attributions: list[ShapAttribution]
    simulated: bool = True


def _build_features(
    invoice: CanonicalInvoice,
    history: BuyerHistoryMetrics,
    avg_history_amount: float | None,
) -> np.ndarray:
    try:
        inv_dt = date.fromisoformat(invoice.invoice_date)
        due_dt = date.fromisoformat(invoice.due_date)
        days_to_due = float(max(1, (due_dt - inv_dt).days))
    except ValueError:
        days_to_due = 30.0

    baseline = (
        avg_history_amount
        if avg_history_amount and avg_history_amount > 0
        else invoice.total
    )
    ratio = float(invoice.total / max(baseline, 1.0))
    return np.array(
        [
            [
                float(history.avg_days_beyond_terms),
                float(history.dispute_rate),
                float(history.concentration),
                ratio,
                days_to_due,
            ]
        ],
        dtype=float,
    )


def _generate_synthetic_dataset(
    n_samples: int = 500, seed: int = 42
) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    dbt = rng.uniform(0.0, 45.0, size=n_samples)
    dispute = rng.uniform(0.0, 0.25, size=n_samples)
    conc = rng.uniform(0.05, 0.85, size=n_samples)
    ratio = rng.uniform(0.4, 3.0, size=n_samples)
    days = rng.integers(15, 95, size=n_samples).astype(float)

    x = np.column_stack([dbt, dispute, conc, ratio, days])
    # Synthetic default logit driven by late payment, disputes, concentration, and oversized invoice
    logit = -3.2 + 0.08 * dbt + 10.0 * dispute + 1.5 * conc + 0.6 * np.maximum(0.0, ratio - 1.5)
    prob = 1.0 / (1.0 + np.exp(-logit))
    y = (rng.uniform(0.0, 1.0, size=n_samples) < prob).astype(int)
    return x, y


class AdvisoryXgbRiskModel:
    """XGBoost classifier paired with SHAP TreeExplainer for explainable advisory PD."""

    def __init__(self, model: XGBClassifier) -> None:
        self.model = model
        self.explainer = shap.TreeExplainer(model)

    @classmethod
    def train_synthetic(cls, seed: int = 42) -> AdvisoryXgbRiskModel:
        """Train an XGBoost classifier on synthetic buyer-payment features."""
        x, y = _generate_synthetic_dataset(seed=seed)
        model = XGBClassifier(
            n_estimators=40,
            max_depth=3,
            learning_rate=0.1,
            eval_metric="logloss",
            random_state=seed,
        )
        model.fit(x, y)
        return cls(model=model)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.model, path)

    @classmethod
    def load_or_train(cls, settings: Settings | None = None) -> AdvisoryXgbRiskModel:
        cfg = settings or get_settings()
        if cfg.xgb_model_path.exists():
            try:
                loaded = joblib.load(cfg.xgb_model_path)
                if isinstance(loaded, XGBClassifier):
                    return cls(model=loaded)
            except Exception:
                pass
        wrapper = cls.train_synthetic()
        wrapper.save(cfg.xgb_model_path)
        return wrapper

    def explain(
        self,
        invoice: CanonicalInvoice,
        history: BuyerHistoryMetrics,
        avg_history_amount: float | None = None,
    ) -> AdvisoryRiskResult:
        """Predict advisory PD and compute exact SHAP feature attributions."""
        x = _build_features(invoice, history, avg_history_amount)
        prob_default = float(self.model.predict_proba(x)[0][1])

        shap_vals = self.explainer.shap_values(x)
        if isinstance(shap_vals, list):
            sv = np.asarray(shap_vals[-1])[0]
        else:
            arr = np.asarray(shap_vals)
            sv = arr[0, :, 1] if arr.ndim == 3 else arr[0]

        expected_val = self.explainer.expected_value
        if isinstance(expected_val, (list, np.ndarray)):
            base_val = float(np.asarray(expected_val).flat[-1])
        else:
            base_val = float(expected_val)

        attributions = [
            ShapAttribution(
                feature=name,
                value=round(float(x[0, idx]), 4),
                shap_value=round(float(sv[idx]), 4),
            )
            for idx, name in enumerate(FEATURE_NAMES)
        ]
        return AdvisoryRiskResult(
            advisory_pd=round(max(0.0, min(1.0, prob_default)), 4),
            base_value=round(base_val, 4),
            attributions=attributions,
            simulated=True,
        )
