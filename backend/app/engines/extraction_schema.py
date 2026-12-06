from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExtractedLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    line_total: Decimal = Field(ge=0)


class InvoiceExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_number: str | None = Field(default=None, max_length=80)
    invoice_date: date | None = None
    supplier_name: str | None = Field(default=None, max_length=200)
    supplier_tax_id: str | None = Field(default=None, max_length=15)
    buyer_name: str | None = Field(default=None, max_length=200)
    buyer_tax_id: str | None = Field(default=None, max_length=15)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    subtotal: Decimal | None = Field(default=None, ge=0)
    tax_amount: Decimal | None = Field(default=None, ge=0)
    total_amount: Decimal | None = Field(default=None, ge=0)
    line_items: list[ExtractedLineItem] = Field(default_factory=list)
    confidence: Literal["high", "low"] = "low"
    missing_fields: list[str] = Field(default_factory=list)
    extractor: Literal["text-layer", "ocr"] = "text-layer"
