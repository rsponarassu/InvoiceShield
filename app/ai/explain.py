"""Explainable narrative builder: deterministic template + guarded optional LLM rewrite."""

from __future__ import annotations

import json
import re

from app.ai.extraction import HttpxLLMProvider, LLMProvider
from app.core.config import Settings, get_settings
from app.engines.risk import RiskEvaluation

_NUMBER_TOKEN_RE = re.compile(r"-?\d+(?:\.\d+)?")


def render_template_narrative(evaluation: RiskEvaluation) -> str:
    """Build deterministic explanation strictly from RiskEvaluation reason codes."""
    if evaluation.tier == "REJECT":
        reasons = " ".join(rc.sentence for rc in evaluation.reason_codes)
        return (
            f"Decision: REJECT (Trust Score {evaluation.trust_score:.2f}/100). "
            f"{reasons} [Simulated buyer history & illustrative PD/LGD]."
        )

    reasons = " ".join(rc.sentence for rc in evaluation.reason_codes)
    return (
        f"Decision: {evaluation.tier} with Trust Score {evaluation.trust_score:.2f}/100. "
        f"Advance rate {evaluation.advance_rate*100:.2f}%, "
        f"fee rate {evaluation.fee_rate*100:.2f}%, "
        f"illustrative expected loss {evaluation.expected_loss:.2f} "
        f"(PD {evaluation.pd*100:.2f}%, LGD {evaluation.lgd*100:.0f}%). "
        f"Breakdown: {reasons}"
    )


def _extract_numeric_tokens(text: str) -> set[str]:
    """Extract normalized numeric strings for factual grounding checks."""
    tokens: set[str] = set()
    for match in _NUMBER_TOKEN_RE.findall(text):
        try:
            num = float(match)
            tokens.add(f"{num:.4f}".rstrip("0").rstrip("."))
        except ValueError:
            continue
    return tokens


def rewrite_narrative_with_guard(
    evaluation: RiskEvaluation,
    provider: LLMProvider | None,
) -> tuple[str, str]:
    """Generate narrative via template or guarded LLM rewrite (falls back on new numbers)."""
    template = render_template_narrative(evaluation)
    if provider is None:
        return template, "template"

    allowed_numbers = _extract_numeric_tokens(template)
    system_prompt = (
        "You are a financial risk narrative writer. Rewrite the provided risk decision "
        "into 2-3 clear sentences. CRITICAL RULE: Do NOT introduce ANY number, percentage, "
        "amount, or fact not present in the provided JSON facts. "
        'Return JSON ONLY: {"narrative": "..."}.'
    )
    facts_payload = json.dumps(
        {
            "trust_score": evaluation.trust_score,
            "tier": evaluation.tier,
            "advance_rate_pct": round(evaluation.advance_rate * 100, 2),
            "fee_rate_pct": round(evaluation.fee_rate * 100, 2),
            "expected_loss": evaluation.expected_loss,
            "pd_pct": round(evaluation.pd * 100, 2),
            "lgd_pct": round(evaluation.lgd * 100, 0),
            "reason_codes": [
                {"code": rc.code, "sentence": rc.sentence, "contribution": rc.contribution}
                for rc in evaluation.reason_codes
            ],
        }
    )
    try:
        raw = provider.complete_json(system_prompt, facts_payload)
        parsed = json.loads(raw)
        candidate = str(parsed.get("narrative", "")).strip()
        if not candidate:
            return template, "template"
        candidate_numbers = _extract_numeric_tokens(candidate)
        if not candidate_numbers.issubset(allowed_numbers):
            return template, "template"
        return candidate, "llm"
    except Exception:
        return template, "template"


def build_narrative(
    evaluation: RiskEvaluation,
    settings: Settings | None = None,
) -> tuple[str, str]:
    """Build narrative using configured provider (template by default)."""
    cfg = settings or get_settings()
    if cfg.llm_provider == "none":
        return render_template_narrative(evaluation), "template"
    return rewrite_narrative_with_guard(evaluation, HttpxLLMProvider(cfg))
