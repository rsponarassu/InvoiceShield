"""Deterministic risk scorecard engine with hard-rule overrides and explainable reason codes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.engines.verification import CheckResult
from app.schemas.invoice import VerificationOutcome, VerificationSeverity

# Illustrative monotonic mapping: Trust Score floor -> Probability of Default (PD)
PD_MONOTONIC_TABLE: tuple[tuple[float, float], ...] = (
    (90.0, 0.015),
    (80.0, 0.025),
    (75.0, 0.035),
    (65.0, 0.060),
    (50.0, 0.100),
    (0.0, 0.250),
)
DEFAULT_LGD = 0.45


@dataclass(frozen=True)
class ReasonCode:
    """Single explainable scorecard factor."""

    code: str
    sentence: str
    contribution: float


@dataclass(frozen=True)
class BuyerHistoryMetrics:
    """Synthetic buyer payment metrics used by the scorecard."""

    avg_days_beyond_terms: float = 4.0
    dispute_rate: float = 0.02
    concentration: float = 0.25
    simulated: bool = True


@dataclass(frozen=True)
class RiskEvaluation:
    """Complete deterministic underwriting decision and pricing terms."""

    trust_score: float
    tier: Literal["AUTO_OFFER", "REVIEW", "REJECT"]
    advance_rate: float
    fee_rate: float
    expected_loss: float
    pd: float
    lgd: float
    anomaly_score: float
    reason_codes: list[ReasonCode]
    hard_rejected: bool


def lookup_pd(trust_score: float) -> float:
    """Map Trust Score monotonically to illustrative Probability of Default."""
    for threshold, pd_val in PD_MONOTONIC_TABLE:
        if trust_score >= threshold:
            return pd_val
    return 0.250


def compute_buyer_history_ratio(history: BuyerHistoryMetrics) -> float:
    """Score synthetic buyer payment behavior in [0.0, 1.0]."""
    # Penalize late payment (>0 DBT), historical disputes, and excessive concentration
    dbt_penalty = min(0.50, max(0.0, history.avg_days_beyond_terms) / 60.0)
    dispute_penalty = min(0.35, max(0.0, history.dispute_rate) * 3.0)
    conc_penalty = min(0.15, max(0.0, history.concentration - 0.30) * 0.5)
    return round(max(0.0, min(1.0, 1.0 - dbt_penalty - dispute_penalty - conc_penalty)), 4)


def compute_verification_pass_ratio(checks: list[CheckResult]) -> float:
    """Compute weighted pass ratio in [0.0, 1.0] across verification rules."""
    if not checks:
        return 0.0
    total_weight = sum(c.weight for c in checks)
    if total_weight <= 0:
        return 0.0
    earned = 0.0
    for c in checks:
        if c.outcome == VerificationOutcome.PASS:
            earned += c.weight
        elif c.outcome == VerificationOutcome.WARN:
            earned += 0.5 * c.weight
    return round(max(0.0, min(1.0, earned / total_weight)), 4)


def evaluate_risk(
    *,
    invoice_total: float,
    checks: list[CheckResult],
    duplicate_status: str,
    lien_state: str,
    buyer_decision: str,
    buyer_history: BuyerHistoryMetrics,
    anomaly_score: float,
    auto_offer_threshold: float = 75.0,
    review_threshold: float = 50.0,
) -> RiskEvaluation:
    """Evaluate hard rejection rules first, then deterministic 0-100 Trust Score."""
    reason_codes: list[ReasonCode] = []
    hard_reasons: list[tuple[str, str]] = []

    if duplicate_status == "exact_duplicate":
        hard_reasons.append(
            (
                "HARD_EXACT_DUPLICATE",
                "Exact duplicate invoice detected by canonical fingerprint or file SHA-256.",
            )
        )
    if lien_state != "NONE":
        hard_reasons.append(
            (
                "HARD_EXISTING_LIEN",
                f"Privacy-preserving lien registry reports active state {lien_state}.",
            )
        )
    critical_failures = [
        c
        for c in checks
        if c.outcome == VerificationOutcome.FAIL and c.severity == VerificationSeverity.CRITICAL
    ]
    if critical_failures:
        names = ", ".join(c.check_name for c in critical_failures)
        hard_reasons.append(
            (
                "HARD_CRITICAL_VERIFICATION",
                f"Critical deterministic verification failure(s): {names}.",
            )
        )
    if buyer_decision == "disputed":
        hard_reasons.append(
            (
                "HARD_BUYER_DISPUTE",
                "Buyer explicitly disputed this invoice via confirmation link.",
            )
        )

    if hard_reasons:
        for code, sentence in hard_reasons:
            reason_codes.append(ReasonCode(code=code, sentence=sentence, contribution=-100.0))
        pd_val = lookup_pd(0.0)
        return RiskEvaluation(
            trust_score=0.0,
            tier="REJECT",
            advance_rate=0.0,
            fee_rate=0.0,
            expected_loss=0.0,
            pd=pd_val,
            lgd=DEFAULT_LGD,
            anomaly_score=anomaly_score,
            reason_codes=reason_codes,
            hard_rejected=True,
        )

    # Soft / scorecard components (sum up to 100 points)
    ver_ratio = compute_verification_pass_ratio(checks)
    ver_pts = round(40.0 * ver_ratio, 2)
    reason_codes.append(
        ReasonCode(
            code="VERIFICATION_SCORE",
            sentence=(
                f"Deterministic verification weighted pass ratio is {ver_ratio*100:.1f}% "
                f"({ver_pts:.1f}/40 pts)."
            ),
            contribution=ver_pts,
        )
    )

    if buyer_decision == "accepted":
        buyer_pts = 20.0
        reason_codes.append(
            ReasonCode(
                code="BUYER_CONFIRMED",
                sentence="Buyer confirmed invoice validity via signed link (20.0/20 pts).",
                contribution=20.0,
            )
        )
    else:
        buyer_pts = 0.0
        reason_codes.append(
            ReasonCode(
                code="BUYER_PENDING",
                sentence="Buyer confirmation is still pending (0.0/20 pts).",
                contribution=0.0,
            )
        )

    hist_ratio = compute_buyer_history_ratio(buyer_history)
    hist_pts = round(25.0 * hist_ratio, 2)
    reason_codes.append(
        ReasonCode(
            code="BUYER_HISTORY_SIMULATED",
            sentence=(
                f"Simulated buyer history (DBT {buyer_history.avg_days_beyond_terms:.1f}d, "
                f"dispute rate {buyer_history.dispute_rate*100:.1f}%, "
                f"concentration {buyer_history.concentration*100:.0f}%) "
                f"scored {hist_pts:.1f}/25 pts."
            ),
            contribution=hist_pts,
        )
    )

    anom_clamped = max(0.0, min(1.0, anomaly_score))
    anom_pts = round(15.0 * (1.0 - anom_clamped), 2)
    reason_codes.append(
        ReasonCode(
            code="ANOMALY_MODEL",
            sentence=(
                f"IsolationForest anomaly score is {anom_clamped:.3f} "
                f"({anom_pts:.1f}/15 pts)."
            ),
            contribution=anom_pts,
        )
    )

    raw_score = ver_pts + buyer_pts + hist_pts + anom_pts
    if duplicate_status == "possible_duplicate":
        raw_score -= 30.0
        reason_codes.append(
            ReasonCode(
                code="POSSIBLE_DUPLICATE_PENALTY",
                sentence="Near-duplicate similarity penalty applied (-30.0 pts).",
                contribution=-30.0,
            )
        )

    trust_score = round(max(0.0, min(100.0, raw_score)), 2)

    if trust_score >= auto_offer_threshold:
        tier: Literal["AUTO_OFFER", "REVIEW", "REJECT"] = "AUTO_OFFER"
        # Linear 85% -> 90% across 75..100
        frac = (trust_score - auto_offer_threshold) / max(100.0 - auto_offer_threshold, 1.0)
        advance_rate = round(0.85 + 0.05 * frac, 4)
    elif trust_score >= review_threshold:
        tier = "REVIEW"
        # Linear 70% -> 80% across 50..74.99
        frac = (trust_score - review_threshold) / max(
            auto_offer_threshold - review_threshold, 1.0
        )
        advance_rate = round(0.70 + 0.10 * frac, 4)
    else:
        tier = "REJECT"
        advance_rate = 0.0

    # Fee = base 1.0% + 0.04% per point below 100
    fee_rate = round(0.01 + 0.0004 * max(0.0, 100.0 - trust_score), 4) if tier != "REJECT" else 0.0
    pd_val = lookup_pd(trust_score)
    exposure = invoice_total * advance_rate
    expected_loss = round(pd_val * DEFAULT_LGD * exposure, 2)

    return RiskEvaluation(
        trust_score=trust_score,
        tier=tier,
        advance_rate=advance_rate,
        fee_rate=fee_rate,
        expected_loss=expected_loss,
        pd=pd_val,
        lgd=DEFAULT_LGD,
        anomaly_score=anom_clamped,
        reason_codes=reason_codes,
        hard_rejected=False,
    )
