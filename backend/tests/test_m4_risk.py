from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.engines.risk import DIMENSION_WEIGHTS, evaluate_risk, tier_for_score
from app.services.confirmation_tokens import issue_confirmation_token, verify_confirmation_token


def test_signed_confirmation_token_signature_and_expiry() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    token, digest, expires = issue_confirmation_token("invoice-1", "s" * 64, now)
    assert verify_confirmation_token(token, "s" * 64, now) is not None
    assert len(digest) == 64
    assert expires == now + timedelta(days=7)
    assert verify_confirmation_token(token, "x" * 64, now) is None
    encoded, signature = token.split(".")
    changed = f"{encoded[:-1]}{'A' if encoded[-1] != 'A' else 'B'}.{signature}"
    assert verify_confirmation_token(changed, "s" * 64, now) is None
    assert verify_confirmation_token(token, "s" * 64, expires) is None


def test_tier_threshold_boundaries_are_deterministic() -> None:
    assert tier_for_score(75) == "AUTO_OFFER"
    assert tier_for_score(74) == "REVIEW"
    assert tier_for_score(50) == "REVIEW"
    assert tier_for_score(49) == "REJECT"
    assert tier_for_score(None) == "INSUFFICIENT"
    assert tier_for_score(80, 80, 55) == "AUTO_OFFER"
    with pytest.raises(ValueError):
        tier_for_score(80, 50, 50)


def test_known_synthetic_buyer_has_transparent_score_and_offer_arithmetic() -> None:
    arguments = {
        "verification_outcomes": ["pass"] * 5,
        "buyer_accepted": True,
        "buyer_tax_id": "29PQRSX5678T1Z1",
        "amount": Decimal("15000.00"),
    }
    result = evaluate_risk(**arguments)
    repeated = evaluate_risk(**arguments)
    assert result == repeated
    assert result["coverage"] == 1.0
    assert result["score_status"] == "complete"
    assert result["tier"] == "AUTO_OFFER"
    assert result["buyer_history_source"] == "Simulated"
    assert {dimension["name"] for dimension in result["dimensions"]} == set(DIMENSION_WEIGHTS)
    contributions = sum(
        float(dimension["weighted_contribution"]) for dimension in result["dimensions"]
    )
    assert contributions == pytest.approx(93.25, abs=0.02)
    assert all("contributes" in reason for reason in result["reason_codes"])
    assert result["advance_rate"] == 0.9
    assert result["advance_amount"] == "13500.00"
    assert result["fee"] == "270.00"
    assert Decimal(str(result["expected_loss"])) == (
        Decimal(str(result["probability_of_default"]))
        * Decimal(str(result["loss_given_default"]))
        * Decimal(str(result["advance_amount"]))
    ).quantize(Decimal("0.01"))


def test_unknown_history_reduces_coverage_and_withholds_offer() -> None:
    result = evaluate_risk(
        verification_outcomes=["pass"] * 5,
        buyer_accepted=True,
        buyer_tax_id="unknown-synthetic-id",
        amount=Decimal("15000.00"),
    )
    assert result["coverage"] == 0.65
    assert result["score_status"] == "provisional"
    assert result["buyer_history_source"] == "Unavailable"
    assert result["offer_eligible"] is False
    assert result["fee"] is None
    assert all(
        dimension["name"] not in {"average_days_late", "dispute_rate", "buyer_concentration"}
        for dimension in result["dimensions"]
    )


def test_scoring_requires_verified_checks_and_buyer_acceptance() -> None:
    with pytest.raises(ValueError, match="accept"):
        evaluate_risk(
            verification_outcomes=["pass"],
            buyer_accepted=False,
            buyer_tax_id=None,
            amount=Decimal("1"),
        )
    with pytest.raises(ValueError, match="verification"):
        evaluate_risk(
            verification_outcomes=["warn"],
            buyer_accepted=True,
            buyer_tax_id=None,
            amount=Decimal("1"),
        )
