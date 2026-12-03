"""Invoice canonical fingerprinting, near-duplicate similarity, and perceptual dedup."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.core.crypto import dhash_hamming_distance
from app.schemas.invoice import CanonicalInvoice


def normalize_identifier(value: str) -> str:
    """Lowercase and strip spaces, hyphens, slashes, and punctuation."""
    return re.sub(r"[^a-z0-9]", "", value.strip().lower())


def to_minor_units(amount: float) -> int:
    """Convert decimal monetary amount to integer minor units (e.g. cents/paise)."""
    return int(round(amount * 100))


def compute_invoice_fingerprint(
    *,
    supplier_tax_id: str,
    buyer_tax_id: str,
    invoice_number: str,
    invoice_date: str,
    total_amount: float,
    currency: str,
    pepper: str,
) -> str:
    """Compute privacy-preserving HMAC-SHA256 commitment for an invoice."""
    canonical_payload = "|".join(
        [
            normalize_identifier(supplier_tax_id),
            normalize_identifier(buyer_tax_id),
            normalize_identifier(invoice_number),
            invoice_date.strip(),
            str(to_minor_units(total_amount)),
            currency.strip().upper(),
        ]
    )
    return hmac.new(
        pepper.encode("utf-8"),
        canonical_payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def fingerprint_from_canonical(invoice: CanonicalInvoice, pepper: str) -> str:
    """Compute canonical fingerprint directly from a CanonicalInvoice."""
    return compute_invoice_fingerprint(
        supplier_tax_id=invoice.supplier.tax_id,
        buyer_tax_id=invoice.buyer.tax_id,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        total_amount=invoice.total,
        currency=invoice.currency,
        pepper=pepper,
    )


def levenshtein_distance(a: str, b: str) -> int:
    """Compute Levenshtein edit distance between two strings."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)

    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def tfidf_char_cosine_similarity(text_a: str, text_b: str) -> float:
    """Compute TF-IDF character n-gram cosine similarity in [0.0, 1.0]."""
    norm_a = " ".join(text_a.lower().split())
    norm_b = " ".join(text_b.lower().split())
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    matrix = vectorizer.fit_transform([norm_a, norm_b])
    sim = cosine_similarity(matrix[0:1], matrix[1:2])[0][0]
    return float(max(0.0, min(1.0, sim)))


@dataclass(frozen=True)
class ExistingInvoiceCandidate:
    """Minimal projection of an existing invoice for duplicate comparison."""

    invoice_id: str
    fingerprint: str | None
    supplier_tax_id: str
    buyer_tax_id: str
    invoice_number: str
    total_minor: int
    concat_descriptions: str
    doc_sha256: str | None = None
    doc_dhash: str | None = None


@dataclass(frozen=True)
class DuplicateAssessment:
    """Result of exact, near-duplicate, and file-level duplicate detection."""

    status: str  # "none" | "exact_duplicate" | "possible_duplicate"
    matched_invoice_id: str | None = None
    similarity_score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


def assess_duplicates(
    *,
    invoice: CanonicalInvoice,
    fingerprint: str,
    doc_sha256: str,
    doc_dhash: str | None,
    candidates: list[ExistingInvoiceCandidate],
    self_invoice_id: str | None = None,
) -> DuplicateAssessment:
    """Evaluate exact fingerprint match, near-duplicate similarity, and file/visual similarity."""
    norm_sup = normalize_identifier(invoice.supplier.tax_id)
    norm_buy = normalize_identifier(invoice.buyer.tax_id)
    norm_inv_num = normalize_identifier(invoice.invoice_number)
    total_minor = to_minor_units(invoice.total)
    concat_desc = " | ".join(item.description for item in invoice.line_items)

    # 1. Exact fingerprint or exact file SHA-256 match
    for cand in candidates:
        if self_invoice_id and cand.invoice_id == self_invoice_id:
            continue
        if cand.fingerprint == fingerprint:
            return DuplicateAssessment(
                status="exact_duplicate",
                matched_invoice_id=cand.invoice_id,
                similarity_score=1.0,
                reasons=["Canonical invoice HMAC fingerprint matches an existing submission"],
                details={"match_type": "fingerprint", "matched_invoice_id": cand.invoice_id},
            )
        if cand.doc_sha256 and cand.doc_sha256 == doc_sha256:
            return DuplicateAssessment(
                status="exact_duplicate",
                matched_invoice_id=cand.invoice_id,
                similarity_score=1.0,
                reasons=["Uploaded invoice PDF SHA-256 matches an existing document"],
                details={"match_type": "file_sha256", "matched_invoice_id": cand.invoice_id},
            )

    # 2. Near-duplicate: same parties, amount <=2% with TF-IDF >= 0.85 or edit distance <= 2;
    #    or same parties with amount <=5% and visually similar dhash (<= 6).
    best_match_id: str | None = None
    best_score = 0.0
    best_reasons: list[str] = []
    best_details: dict[str, Any] = {}
    visually_similar_ids: list[str] = []

    for cand in candidates:
        if self_invoice_id and cand.invoice_id == self_invoice_id:
            continue
        same_parties = (
            normalize_identifier(cand.supplier_tax_id) == norm_sup
            and normalize_identifier(cand.buyer_tax_id) == norm_buy
        )
        reasons: list[str] = []
        details: dict[str, Any] = {}
        score = 0.0

        hamming: int | None = None
        if doc_dhash and cand.doc_dhash:
            hamming = dhash_hamming_distance(doc_dhash, cand.doc_dhash)
            if hamming <= 6:
                visually_similar_ids.append(cand.invoice_id)
                details["dhash_hamming_distance"] = hamming
                details["visually_similar"] = True

        if same_parties:
            denom = max(cand.total_minor, total_minor, 1)
            amt_diff_pct = abs(cand.total_minor - total_minor) / denom
            text_sim = tfidf_char_cosine_similarity(concat_desc, cand.concat_descriptions)
            edit_dist = levenshtein_distance(
                norm_inv_num, normalize_identifier(cand.invoice_number)
            )
            details["amount_diff_pct"] = round(amt_diff_pct, 4)
            details["tfidf_similarity"] = round(text_sim, 4)
            details["invoice_number_edit_distance"] = edit_dist

            if amt_diff_pct <= 0.02:
                if text_sim >= 0.85:
                    reasons.append(
                        f"Line-item descriptions are {text_sim:.2f} TF-IDF similar with amount "
                        f"within {amt_diff_pct*100:.2f}%"
                    )
                    score = max(score, text_sim)
                if edit_dist <= 2:
                    reasons.append(
                        f"Invoice number edit distance is {edit_dist} with amount within "
                        f"{amt_diff_pct*100:.2f}%"
                    )
                    score = max(score, 0.90 if edit_dist <= 1 else 0.85)

            if hamming is not None and hamming <= 6 and amt_diff_pct <= 0.05:
                reasons.append(
                    f"Rendered page perceptual dhash Hamming distance is {hamming} (<= 6) "
                    f"for same parties within {amt_diff_pct*100:.2f}% amount"
                )
                visual_score = round(1.0 - (hamming / 64.0), 4)
                score = max(score, visual_score)

        if reasons and score > best_score:
            best_score = score
            best_match_id = cand.invoice_id
            best_reasons = reasons
            best_details = details

    if best_match_id is not None:
        return DuplicateAssessment(
            status="possible_duplicate",
            matched_invoice_id=best_match_id,
            similarity_score=round(best_score, 4),
            reasons=best_reasons,
            details={
                **best_details,
                "matched_invoice_id": best_match_id,
                "visually_similar_invoice_ids": visually_similar_ids,
            },
        )

    return DuplicateAssessment(
        status="none",
        details={"visually_similar_invoice_ids": visually_similar_ids}
        if visually_similar_ids
        else {},
    )
