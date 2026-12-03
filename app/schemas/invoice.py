"""Canonical invoice schema, domain status enums, and API response schemas."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class InvoiceStatus(StrEnum):
    """Invoice lifecycle states."""

    SUBMITTED = "SUBMITTED"
    VERIFIED = "VERIFIED"
    FLAGGED = "FLAGGED"
    CONFIRMED = "CONFIRMED"
    OFFERED = "OFFERED"
    FINANCED = "FINANCED"
    SETTLED = "SETTLED"
    DISPUTED = "DISPUTED"
    REJECTED = "REJECTED"


class VerificationOutcome(StrEnum):
    """Outcome of a single verification rule."""

    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class VerificationSeverity(StrEnum):
    """Severity classification of a verification rule."""

    NORMAL = "normal"
    CRITICAL = "critical"


class PartySchema(BaseModel):
    """Supplier or buyer identity extracted from a document."""

    name: str = Field(min_length=1, max_length=255)
    tax_id: str = Field(min_length=1, max_length=64)


class LineItemSchema(BaseModel):
    """Single invoice line item."""

    description: str = Field(min_length=1, max_length=500)
    quantity: float = Field(gt=0)
    unit_price: float = Field(ge=0)
    tax_rate: float = Field(ge=0, le=1.0)
    amount: float = Field(ge=0)


class CanonicalInvoice(BaseModel):
    """Canonical structured invoice representation produced by extractors."""

    invoice_number: str = Field(min_length=1, max_length=128)
    invoice_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    due_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    currency: str = Field(min_length=3, max_length=8, default="INR")
    supplier: PartySchema
    buyer: PartySchema
    line_items: list[LineItemSchema] = Field(min_length=1)
    subtotal: float = Field(ge=0)
    tax_total: float = Field(ge=0)
    total: float = Field(gt=0)
    po_reference: str | None = None
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    extraction_method: Literal["text_layer", "llm"] = "text_layer"
    simulated: bool = False


class DocumentOut(BaseModel):
    """Public metadata for an encrypted off-chain document."""

    id: str
    doc_type: str
    filename: str
    sha256: str
    perceptual_hash: str | None = None
    created_at: datetime


class VerificationResultOut(BaseModel):
    """Serialized verification check result."""

    check_name: str
    outcome: VerificationOutcome
    severity: VerificationSeverity
    weight: float
    evidence: dict[str, Any]
    simulated: bool = False


class ReasonCodeOut(BaseModel):
    """Explainable risk factor contributing to Trust Score."""

    code: str
    sentence: str
    contribution: float
    metadata: dict[str, Any] | None = None


class ShapAttributionOut(BaseModel):
    """SHAP feature attribution from the advisory XGBoost risk model."""

    feature: str
    value: float
    shap_value: float


class OfferOut(BaseModel):
    """Financing offer and explainable risk scorecard output."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": "offer-uuid",
                "invoice_id": "inv-uuid",
                "trust_score": 88.5,
                "tier": "AUTO_OFFER",
                "advance_rate": 0.877,
                "fee_rate": 0.0146,
                "expected_loss": 210.4,
                "pd": 0.03,
                "lgd": 0.45,
                "anomaly_score": 0.12,
                "reason_codes": [
                    {
                        "code": "VERIFICATION_PASS",
                        "sentence": "All deterministic verification checks passed (40.0/40 pts).",
                        "contribution": 40.0,
                    }
                ],
                "narrative": "Trust Score 88.5/100 (AUTO_OFFER)...",
                "narrative_source": "template",
                "simulated": True,
                "created_at": "2026-12-02T12:00:00Z",
            }
        }
    )

    id: str
    invoice_id: str
    trust_score: float
    tier: Literal["AUTO_OFFER", "REVIEW", "REJECT"]
    advance_rate: float
    fee_rate: float
    expected_loss: float
    pd: float
    lgd: float
    anomaly_score: float
    advisory_pd_xgb: float | None = None
    shap_attributions: list[ShapAttributionOut] = Field(default_factory=list)
    reason_codes: list[ReasonCodeOut]
    narrative: str
    narrative_source: str
    simulated: bool = True
    created_at: datetime


class BuyerConfirmationOut(BaseModel):
    """Buyer confirmation state attached to an invoice."""

    decision: Literal["pending", "accepted", "disputed"]
    comment: str | None = None
    responded_at: datetime | None = None


class InvoiceSummaryOut(BaseModel):
    """Summary item for GET /invoices listing."""

    id: str
    invoice_number: str
    invoice_date: str
    due_date: str
    currency: str
    supplier_name: str
    supplier_tax_id: str
    buyer_name: str
    buyer_tax_id: str
    total: float
    status: InvoiceStatus
    fingerprint: str | None = None
    duplicate_status: str | None = None
    created_at: datetime


class InvoiceDetailOut(BaseModel):
    """Full invoice details including timeline, verification, confirmation, and offer."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": "inv-uuid",
                "status": "VERIFIED",
                "canonical": {
                    "invoice_number": "INV-2026-0001",
                    "invoice_date": "2026-11-01",
                    "due_date": "2026-12-01",
                    "currency": "INR",
                    "supplier": {"name": "Apex Precision", "tax_id": "27AAACS1234F1Z5"},
                    "buyer": {"name": "Bharat Heavy", "tax_id": "29AABCB5678G1Z2"},
                    "line_items": [],
                    "subtotal": 15000.0,
                    "tax_total": 2700.0,
                    "total": 17700.0,
                    "po_reference": "PO-2026-0001",
                    "extraction_confidence": 0.98,
                    "extraction_method": "text_layer",
                    "simulated": False,
                },
                "fingerprint": "a" * 64,
                "duplicate_status": "none",
                "duplicate_details": {},
                "status_history": [],
                "documents": [],
                "verification_results": [],
                "confirmation": None,
                "offer": None,
                "lien_state": "NONE",
                "simulated_flags": {"gstin_lookup": True, "buyer_history": True},
                "created_at": "2026-12-02T12:00:00Z",
            }
        }
    )

    id: str
    status: InvoiceStatus
    canonical: CanonicalInvoice
    fingerprint: str | None = None
    duplicate_status: str | None = None
    duplicate_details: dict[str, Any] | None = None
    status_history: list[dict[str, Any]]
    documents: list[DocumentOut]
    verification_results: list[VerificationResultOut]
    confirmation: BuyerConfirmationOut | None = None
    offer: OfferOut | None = None
    lien_state: str = "NONE"
    simulated_flags: dict[str, bool] = Field(default_factory=dict)
    created_at: datetime


class InvoiceListOut(BaseModel):
    """Paginated/filtered invoice listing response."""

    items: list[InvoiceSummaryOut]
    total: int
