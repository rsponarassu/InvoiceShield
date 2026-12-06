import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Protocol

import pdfplumber
from pydantic import ValidationError

from app.engines.extraction_schema import InvoiceExtraction


class Extractor(Protocol):
    def extract(self, pdf_bytes: bytes) -> InvoiceExtraction: ...


class TextLayerExtractor:
    required_fields = (
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "buyer_name",
        "total_amount",
    )

    @staticmethod
    def _field(text: str, pattern: str) -> str | None:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        return match.group(1).strip() if match else None

    @classmethod
    def _field_any(cls, text: str, patterns: tuple[str, ...]) -> str | None:
        for pattern in patterns:
            value = cls._field(text, pattern)
            if value is not None:
                return value
        return None

    @staticmethod
    def _money(value: str | None) -> Decimal | None:
        if value is None:
            return None
        try:
            return Decimal(value.replace(",", "").replace("₹", "").strip())
        except InvalidOperation:
            return None

    @staticmethod
    def _invoice_date(value: str | None) -> date | None:
        if not value:
            return None
        for format_string in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(value, format_string).date()
            except ValueError:
                continue
        return None

    def extract(self, pdf_bytes: bytes, *, text_override: str | None = None) -> InvoiceExtraction:
        read_error = False
        if text_override is not None:
            text = text_override
        else:
            try:
                with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
                    text = "\n".join(page.extract_text() or "" for page in pdf.pages)
            except Exception:
                text = ""
                read_error = True
        text = text.replace("\u200c", "").replace("\u200d", "")

        money_pattern = (
            r"(?:₹\s*|(?:[A-Z]{3}|[\[\]()|IlO01]{2,5})\s+)?"
            r"([\d,]+(?:\.\d{1,2})?)"
        )
        raw: dict[str, object] = {
            "invoice_number": self._field_any(
                text,
                (
                    r"^\s*Invoice\s*(?:Number|No\.?|#)\s*:?\s*(.+?)\s*$",
                    r"^\s*(?:चालान|बीजक)\s*संख्या\s*:?\s*(.+?)\s*$",
                    r"^\s*விலைப்பட்டியல்\s*எண்\s*:?\s*(.+?)\s*$",
                ),
            ),
            "invoice_date": self._invoice_date(
                self._field_any(
                    text,
                    (
                        r"^\s*Invoice\s*Date\s*:?\s*(\S+)\s*$",
                        r"^\s*(?:चालान|बीजक)\s*(?:दिनांक|तिथि)\s*:?\s*(\S+)\s*$",
                        r"^\s*விலைப்பட்டியல்\s*தேதி\s*:?\s*(\S+)\s*$",
                    ),
                )
            ),
            "supplier_name": self._field_any(
                text,
                (
                    r"^\s*Supplier\s*Name\s*:?\s*(.+)$",
                    r"^\s*(?:आपूर्तिकर्ता|विक्रेता)\s*(?:का\s*)?नाम\s*:?\s*(.+)$",
                    r"^\s*(?:சப்ளையர்|வழங்குநர்|விற்பனையாளர்)\s*பெயர்\s*:?\s*(.+)$",
                ),
            ),
            "supplier_tax_id": self._field_any(
                text,
                (
                    r"^\s*Supplier\s*(?:GSTIN|Tax\s*ID)\s*:?\s*(\S+)\s*$",
                    r"^\s*(?:आपूर्तिकर्ता|विक्रेता)\s*GSTIN\s*:?\s*(\S+)\s*$",
                    r"^\s*(?:சப்ளையர்|வழங்குநர்|விற்பனையாளர்)\s*GSTIN\s*:?\s*(\S+)\s*$",
                ),
            ),
            "buyer_name": self._field_any(
                text,
                (
                    r"^\s*Buyer\s*Name\s*:?\s*(.+)$",
                    r"^\s*(?:खरीदार|क्रेता)\s*(?:का\s*)?नाम\s*:?\s*(.+)$",
                    r"^\s*(?:வாங்குபவர்|வாடிக்கையாளர்)\s*பெயர்\s*:?\s*(.+)$",
                ),
            ),
            "buyer_tax_id": self._field_any(
                text,
                (
                    r"^\s*Buyer\s*(?:GSTIN|Tax\s*ID)\s*:?\s*(\S+)\s*$",
                    r"^\s*(?:खरीदार|क्रेता)\s*GSTIN\s*:?\s*(\S+)\s*$",
                    r"^\s*(?:வாங்குபவர்|வாடிக்கையாளர்)\s*GSTIN\s*:?\s*(\S+)\s*$",
                ),
            ),
            "currency": self._field_any(
                text,
                (
                    r"^\s*Currency\s*:?\s*([A-Z]{3})\s*$",
                    r"^\s*मुद्रा\s*:?\s*([A-Z]{3})\s*$",
                    r"^\s*நாணயம்\s*:?\s*([A-Z]{3})\s*$",
                ),
            ) or "INR",
            "subtotal": self._money(
                self._field_any(
                    text,
                    (
                        rf"^\s*Subtotal\s*:?\s*{money_pattern}\s*$",
                        rf"^\s*(?:उप-योग|उपयोग|कर-पूर्व\s*राशि)\s*:?\s*{money_pattern}\s*$",
                        rf"^\s*(?:துணைத்தொகை|வரி\s*முன்\s*தொகை)\s*:?\s*{money_pattern}\s*$",
                    ),
                )
            ),
            "tax_amount": self._money(
                self._field_any(
                    text,
                    (
                        rf"^\s*(?:Tax|Tax Amount)\s*:?\s*{money_pattern}\s*$",
                        rf"^\s*(?:कर राशि|कर)\s*:?\s*{money_pattern}\s*$",
                        rf"^\s*வரி(?:\s*தொகை)?\s*:?\s*{money_pattern}\s*$",
                    ),
                )
            ),
            "total_amount": self._money(
                self._field_any(
                    text,
                    (
                        rf"^\s*(?:Total|Total Amount)\s*:?\s*{money_pattern}\s*$",
                        rf"^\s*(?:कुल राशि|कुल रकम|कुल योग)\s*:?\s*{money_pattern}\s*$",
                        rf"^\s*(?:மொத்த தொகை|மொத்தம்)\s*:?\s*{money_pattern}\s*$",
                    ),
                )
            ),
            "line_items": self._parse_line_items(text),
            "extractor": "text-layer",
        }
        missing = [field_name for field_name in self.required_fields if raw.get(field_name) is None]
        if read_error:
            missing.append("readable_text_layer")
        raw["missing_fields"] = missing
        raw["confidence"] = "low" if missing else "high"
        try:
            return InvoiceExtraction.model_validate(raw)
        except ValidationError:
            # Never let untrusted PDF field values escape the declared extraction schema.
            return InvoiceExtraction(
                confidence="low",
                missing_fields=list(dict.fromkeys([*missing, "schema_validation"])),
            )

    @staticmethod
    def _parse_line_items(text: str) -> list[dict[str, object]]:
        pattern = re.compile(
            r"^Line Item\s*:\s*(.+?)\s*\|\s*([\d,.]+)\s*\|\s*([\d,.]+)\s*\|\s*([\d,.]+)\s*$",
            re.IGNORECASE | re.MULTILINE,
        )
        items: list[dict[str, object]] = []
        for match in pattern.finditer(text):
            try:
                items.append(
                    {
                        "description": match.group(1).strip(),
                        "quantity": Decimal(match.group(2).replace(",", "")),
                        "unit_price": Decimal(match.group(3).replace(",", "")),
                        "line_total": Decimal(match.group(4).replace(",", "")),
                    }
                )
            except InvalidOperation:
                continue
        return items
