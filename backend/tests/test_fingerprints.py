from datetime import date
from decimal import Decimal

from app.engines.extraction_schema import ExtractedLineItem
from app.engines.fingerprints import (
    FingerprintInputError,
    amounts_within_near_duplicate_tolerance,
    canonical_payload,
    commitment_for_payload,
    line_item_shingles,
    minhash_similarity,
    normalize_identifier,
    pdf_difference_hash,
)
from scripts.generate_samples import DOCUMENTS, generate_pdf


def test_fingerprint_normalizes_parties_invoice_number_date_amount_and_currency() -> None:
    first = canonical_payload(
        "GST 29-AAA-0000A-1-Z5",
        "Buyer Ltd.",
        "INV-123",
        date(2026, 2, 3),
        Decimal("11800.0"),
        "inr",
    )
    second = canonical_payload(
        "gst29aaa0000a1z5",
        " buyer ltd ",
        "inv 123",
        "2026-02-03",
        "11800.00",
        "INR",
    )
    assert first == second
    assert normalize_identifier(" INV-123 ") == "inv123"


def test_hmac_commitment_is_keyed_and_requires_a_local_pepper() -> None:
    payload = "supplier|buyer|inv1|2026-02-03|11800.00|INR"
    assert commitment_for_payload(payload, "p" * 64) == commitment_for_payload(payload, "p" * 64)
    assert commitment_for_payload(payload, "p" * 64) != commitment_for_payload(payload, "q" * 64)
    try:
        commitment_for_payload(payload, "short")
    except FingerprintInputError:
        pass
    else:
        raise AssertionError("A short pepper must be rejected.")


def test_near_duplicate_amount_tolerance_is_relative_and_inclusive() -> None:
    assert amounts_within_near_duplicate_tolerance(Decimal("100"), Decimal("102"))
    assert not amounts_within_near_duplicate_tolerance(Decimal("100"), Decimal("102.05"))
    assert amounts_within_near_duplicate_tolerance(Decimal("0"), Decimal("0"))


def test_minhash_similarity_identical_line_items_is_one() -> None:
    item = ExtractedLineItem(
        description="Industrial fasteners",
        quantity=Decimal("100"),
        unit_price=Decimal("100"),
        line_total=Decimal("10000"),
    )
    shingles = line_item_shingles([item])
    assert minhash_similarity(shingles, shingles) == 1.0
    assert minhash_similarity(set(), shingles) == 0.0


def test_pdf_difference_hash_is_a_64_bit_hex_digest(tmp_path) -> None:
    path = tmp_path / "sample.pdf"
    generate_pdf(path, DOCUMENTS["invoice"])
    digest = pdf_difference_hash(path.read_bytes())
    assert digest is not None
    assert len(digest) == 16
    assert all(character in "0123456789abcdef" for character in digest)


def test_unrenderable_pdf_returns_no_perceptual_hash() -> None:
    assert pdf_difference_hash(b"not a PDF") is None
