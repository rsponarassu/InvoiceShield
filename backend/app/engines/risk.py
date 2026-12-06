from __future__ import annotations

import json
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from sklearn.ensemble import IsolationForest

from app.engines.fingerprints import normalize_identifier

PROFILE_VERSION = "invoiceshield-risk-v1"
DIMENSION_WEIGHTS = {
    "verification": 30,
    "buyer_confirmation": 25,
    "average_days_late": 15,
    "dispute_rate": 10,
    "buyer_concentration": 10,
    "amount_anomaly": 10,
}


@dataclass(frozen=True)
class SimulatedBuyerHistory:
    average_days_late: float
    dispute_rate: float
    concentration: float


# Synthetic demo fixture, keyed by the GSTIN printed in generate_samples.py.
_SIMULATED_BUYER_HISTORY = {
    normalize_identifier("29PQRSX5678T1Z1"): SimulatedBuyerHistory(
        average_days_late=3.0, dispute_rate=0.02, concentration=0.35
    ),
}
_SYNTHETIC_AMOUNT_HISTORY = (
    2500,
    4000,
    6500,
    8000,
    10000,
    12500,
    15000,
    18000,
    25000,
    35000,
    50000,
    80000,
    120000,
    150000,
    220000,
    350000,
)


@lru_cache(maxsize=1)
def _amount_model() -> IsolationForest:
    model = IsolationForest(
        n_estimators=128,
        contamination=0.08,
        random_state=2026,
        max_samples=len(_SYNTHETIC_AMOUNT_HISTORY),
    )
    model.fit([[math.log1p(value)] for value in _SYNTHETIC_AMOUNT_HISTORY])
    return model


def _dimension_score(name: str, value: float) -> float:
    if name == "average_days_late":
        return max(0.0, min(100.0, 100.0 - max(0.0, value) * 5.0))
    if name == "dispute_rate":
        return max(0.0, min(100.0, 100.0 - max(0.0, value) * 500.0))
    if name == "buyer_concentration":
        return max(0.0, min(100.0, 100.0 - max(0.0, value) * 100.0))
    raise ValueError(f"Unsupported numeric risk dimension: {name}")


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def tier_for_score(
    score: int | None, auto_offer_threshold: int = 75, review_threshold: int = 50
) -> str:
    if review_threshold >= auto_offer_threshold:
        raise ValueError("Review threshold must be lower than auto-offer threshold.")
    if score is None:
        return "INSUFFICIENT"
    if score >= auto_offer_threshold:
        return "AUTO_OFFER"
    if score >= review_threshold:
        return "REVIEW"
    return "REJECT"


def evaluate_risk(
    *,
    verification_outcomes: list[str],
    buyer_accepted: bool,
    buyer_tax_id: str | None,
    amount: Decimal,
    auto_offer_threshold: int = 75,
    review_threshold: int = 50,
) -> dict[str, object]:
    if not buyer_accepted:
        raise ValueError("A buyer must accept before risk scoring and offers.")
    if not verification_outcomes or any(outcome != "pass" for outcome in verification_outcomes):
        raise ValueError("Risk scoring requires all deterministic verification checks to pass.")
    tier_for_score(None, auto_offer_threshold, review_threshold)

    dimensions: list[dict[str, object]] = []

    def add_dimension(name: str, score: float, evidence: str) -> None:
        dimensions.append(
            {
                "name": name,
                "weight": DIMENSION_WEIGHTS[name],
                "score": round(max(0.0, min(100.0, score)), 2),
                "evidence": evidence,
                "source": "Deterministic M2 results",
            }
        )

    add_dimension(
        "verification",
        100.0,
        f"All {len(verification_outcomes)} deterministic verification checks passed.",
    )
    add_dimension(
        "buyer_confirmation", 100.0, "Buyer accepted this invoice using a valid signed link."
    )

    history = _SIMULATED_BUYER_HISTORY.get(normalize_identifier(buyer_tax_id))
    if history is not None:
        for name, value, label in (
            ("average_days_late", history.average_days_late, "average days beyond terms"),
            ("dispute_rate", history.dispute_rate, "simulated dispute rate"),
            ("buyer_concentration", history.concentration, "simulated exposure concentration"),
        ):
            score = _dimension_score(name, value)
            add_dimension(
                name,
                score,
                f"{value:.1%}"
                if "rate" in name or "concentration" in name
                else f"{value:.1f} {label}",
            )
            dimensions[-1]["source"] = "Simulated buyer history"
    else:
        # Missing data remains missing and reduces coverage; it is never imputed.
        pass

    if amount <= 0:
        amount_is_anomaly = True
        amount_evidence = "Non-positive invoice exposure is treated as an anomaly."
    else:
        prediction = int(_amount_model().predict([[math.log1p(float(amount))]])[0])
        amount_is_anomaly = prediction == -1
        amount_evidence = (
            f"INR {amount:.2f} is an outlier against the local synthetic amount sample."
            if amount_is_anomaly
            else f"INR {amount:.2f} is within the local synthetic amount range."
        )
    add_dimension("amount_anomaly", 0.0 if amount_is_anomaly else 100.0, amount_evidence)
    dimensions[-1]["source"] = "Simulated IsolationForest"

    available_weight = sum(int(item["weight"]) for item in dimensions)
    coverage = available_weight / sum(DIMENSION_WEIGHTS.values())
    weighted_sum = sum(float(item["score"]) * int(item["weight"]) for item in dimensions)
    trust_score = (
        int(
            Decimal(str(weighted_sum / available_weight)).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        if available_weight >= 60
        else None
    )
    score_status = (
        "complete" if coverage >= 0.8 else "provisional" if coverage >= 0.6 else "insufficient"
    )

    tier = tier_for_score(trust_score, auto_offer_threshold, review_threshold)

    for dimension in dimensions:
        dimension["weighted_contribution"] = round(
            float(dimension["score"]) * int(dimension["weight"]) / available_weight, 2
        )
        dimension["reason"] = (
            f"{dimension['name'].replace('_', ' ').title()}: {dimension['evidence']} "
            f"Score {dimension['score']}/100 contributes "
            f"{dimension['weighted_contribution']} points."
        )
    reason_codes = [str(dimension["reason"]) for dimension in dimensions]

    # Confidence is separate from the score. Simulation caps source quality at 25/100.
    consistency = 100 if verification_outcomes else 0
    confidence_score = int(
        round(0.35 * 25 + 0.30 * (coverage * 100) + 0.20 * consistency + 0.15 * 75)
    )
    confidence_label = (
        "high" if confidence_score >= 80 else "medium" if confidence_score >= 60 else "low"
    )
    if score_status == "insufficient" and confidence_label == "high":
        confidence_label = "medium"

    advance_rate_by_tier = {
        "AUTO_OFFER": Decimal("0.90"),
        "REVIEW": Decimal("0.80"),
        "REJECT": Decimal("0.70"),
    }
    advance_rate = advance_rate_by_tier.get(tier)
    advance_amount: Decimal | None = None
    fee: Decimal | None = None
    probability_of_default: Decimal | None = None
    loss_given_default = Decimal("0.60") if trust_score is not None else None
    expected_loss: Decimal | None = None
    offer_eligible = bool(score_status == "complete" and tier in {"AUTO_OFFER", "REVIEW"})
    if offer_eligible and trust_score is not None and advance_rate is not None:
        advance_amount = _round_money(amount * advance_rate)
        fee = _round_money(advance_amount * Decimal("0.02"))
        probability_of_default = min(
            Decimal("0.20"),
            max(Decimal("0.01"), Decimal(100 - trust_score) / Decimal(100) * Decimal("0.20")),
        ).quantize(Decimal("0.0001"))
        expected_loss = _round_money(probability_of_default * loss_given_default * advance_amount)

    return {
        "profile_version": PROFILE_VERSION,
        "trust_score": trust_score,
        "tier": tier,
        "score_status": score_status,
        "coverage": round(coverage, 4),
        "confidence_score": confidence_score,
        "confidence_label": confidence_label,
        "dimensions": dimensions,
        "reason_codes": reason_codes,
        "buyer_history_source": "Simulated" if history is not None else "Unavailable",
        "amount_anomaly": amount_is_anomaly,
        "advance_rate": float(advance_rate) if advance_rate is not None else None,
        "advance_amount": str(advance_amount) if advance_amount is not None else None,
        "fee": str(fee) if fee is not None else None,
        "probability_of_default": str(probability_of_default)
        if probability_of_default is not None
        else None,
        "loss_given_default": str(loss_given_default) if loss_given_default is not None else None,
        "expected_loss": str(expected_loss) if expected_loss is not None else None,
        "offer_eligible": offer_eligible,
    }


def reason_codes_json(assessment: dict[str, object]) -> str:
    return json.dumps(assessment["reason_codes"], sort_keys=True, separators=(",", ":"))
