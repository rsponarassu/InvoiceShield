from __future__ import annotations

import hashlib
import hmac
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.engines.extraction_schema import InvoiceExtraction

AMOUNT_QUANTUM = Decimal("0.01")
NEAR_DUPLICATE_RELATIVE_TOLERANCE = Decimal("0.02")
MINHASH_PERMUTATIONS = 64
NEAR_DUPLICATE_THRESHOLD = 0.75


class FingerprintInputError(ValueError):
    """Raised when the extracted invoice is insufficient for canonical identity."""


def normalize_identifier(value: str | None) -> str:
    return "".join(character.lower() for character in (value or "") if character.isalnum())


def normalize_amount(value: Decimal | str) -> str:
    amount = Decimal(value).quantize(AMOUNT_QUANTUM, rounding=ROUND_HALF_UP)
    return f"{amount:.2f}"


def party_identifier(tax_id: str | None, name: str | None) -> str:
    normalized_tax_id = normalize_identifier(tax_id)
    return normalized_tax_id or normalize_identifier(name)


def canonical_payload(
    supplier_id: str,
    buyer_id: str,
    invoice_number: str,
    invoice_date: date | str,
    amount: Decimal | str,
    currency: str,
) -> str:
    if isinstance(invoice_date, date):
        normalized_date = invoice_date.isoformat()
    else:
        normalized_date = date.fromisoformat(invoice_date).isoformat()
    fields = (
        normalize_identifier(supplier_id),
        normalize_identifier(buyer_id),
        normalize_identifier(invoice_number),
        normalized_date,
        normalize_amount(amount),
        currency.strip().upper(),
    )
    if not all(fields):
        raise FingerprintInputError(
            "Supplier, buyer, invoice number, date, amount, and currency are required."
        )
    return "|".join(fields)


def commitment_for_payload(payload: str, pepper: str) -> str:
    if not pepper or len(pepper.encode("utf-8")) < 32:
        raise FingerprintInputError("A local fingerprint pepper of at least 32 bytes is required.")
    return hmac.new(pepper.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def fingerprint_invoice(extraction: InvoiceExtraction, pepper: str) -> tuple[str, str, str]:
    supplier_id = party_identifier(extraction.supplier_tax_id, extraction.supplier_name)
    buyer_id = party_identifier(extraction.buyer_tax_id, extraction.buyer_name)
    if extraction.invoice_date is None or extraction.total_amount is None:
        raise FingerprintInputError("Invoice date and total are required to create a fingerprint.")
    payload = canonical_payload(
        supplier_id,
        buyer_id,
        extraction.invoice_number or "",
        extraction.invoice_date,
        extraction.total_amount,
        extraction.currency,
    )
    return commitment_for_payload(payload, pepper), supplier_id, buyer_id


def fingerprint_stored_invoice(invoice: Any, pepper: str) -> tuple[str, str, str]:
    supplier_id = party_identifier(invoice.supplier_tax_id, invoice.supplier_name)
    buyer_id = party_identifier(invoice.buyer_tax_id, invoice.buyer_name)
    if invoice.invoice_date is None or invoice.amount is None:
        raise FingerprintInputError("Invoice date and total are required to create a fingerprint.")
    payload = canonical_payload(
        supplier_id,
        buyer_id,
        invoice.invoice_number or "",
        invoice.invoice_date,
        invoice.amount,
        invoice.currency,
    )
    return commitment_for_payload(payload, pepper), supplier_id, buyer_id


def line_item_shingles(items: list[Any]) -> set[str]:
    shingles: set[str] = set()
    for item in items:
        description = normalize_identifier(getattr(item, "description", ""))
        words = re.findall(r"[a-z0-9]+", (getattr(item, "description", "") or "").lower())
        shingles.update(f"word:{word}" for word in words)
        shingles.update(
            f"pair:{left}_{right}" for left, right in zip(words, words[1:], strict=False)
        )
        quantity = Decimal(str(getattr(item, "quantity", "0"))).normalize()
        price = Decimal(str(getattr(item, "unit_price", "0"))).quantize(AMOUNT_QUANTUM)
        total = Decimal(str(getattr(item, "line_total", "0"))).quantize(AMOUNT_QUANTUM)
        if description:
            shingles.add(f"description:{description}")
        shingles.add(f"quantity:{quantity:f}")
        shingles.add(f"unit_price:{price:.2f}")
        shingles.add(f"line_total:{total:.2f}")
    return shingles


def minhash_similarity(
    left: set[str], right: set[str], permutations: int = MINHASH_PERMUTATIONS
) -> float:
    if not left or not right or permutations <= 0:
        return 0.0
    matches = 0
    for seed in range(permutations):
        left_min = min(
            int.from_bytes(hashlib.sha256(f"{seed}:{token}".encode()).digest()[:8], "big")
            for token in left
        )
        right_min = min(
            int.from_bytes(hashlib.sha256(f"{seed}:{token}".encode()).digest()[:8], "big")
            for token in right
        )
        matches += left_min == right_min
    return matches / permutations


def amounts_within_near_duplicate_tolerance(left: Decimal, right: Decimal) -> bool:
    scale = max(abs(left), abs(right))
    if scale == 0:
        return True
    return abs(left - right) / scale <= NEAR_DUPLICATE_RELATIVE_TOLERANCE


def pdf_difference_hash(pdf_bytes: bytes) -> str | None:
    """Return a 64-bit dHash of the first PDF page, or None if it cannot be rendered."""
    try:
        import pymupdf
        from PIL import Image

        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
            if document.page_count == 0:
                return None
            pixmap = document[0].get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            grayscale = image.convert("L").resize((9, 8))
        value = 0
        for row in range(8):
            for column in range(8):
                value = (value << 1) | int(
                    int(grayscale.getpixel((column, row)))
                    > int(grayscale.getpixel((column + 1, row)))
                )
        return f"{value:016x}"
    except Exception:
        return None
