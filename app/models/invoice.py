"""Invoice, document, verification, confirmation, offer, and history ORM models."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid() -> str:
    return str(uuid4())


class Invoice(Base):
    """Canonical invoice record and financing lifecycle state."""

    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    supplier_org_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("organizations.id"), nullable=True
    )
    submitted_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )

    invoice_number: Mapped[str] = mapped_column(String(128), nullable=False)
    invoice_date: Mapped[str] = mapped_column(String(32), nullable=False)
    due_date: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")

    supplier_name: Mapped[str] = mapped_column(String(255), nullable=False)
    supplier_tax_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    buyer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    buyer_tax_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    po_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)

    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)

    extraction_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    extraction_method: Mapped[str] = mapped_column(String(32), nullable=False, default="text_layer")
    canonical_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SUBMITTED", index=True)
    status_history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    duplicate_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duplicate_details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )
    documents: Mapped[list["Document"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )
    verification_results: Mapped[list["VerificationResult"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )
    confirmation: Mapped["BuyerConfirmation | None"] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", uselist=False
    )
    offer: Mapped["Offer | None"] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", uselist=False
    )


class InvoiceLineItem(Base):
    """Normalized invoice line item stored for similarity & verification checks."""

    __tablename__ = "invoice_line_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_index: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_rate: Mapped[float] = mapped_column(Float, nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)

    invoice: Mapped[Invoice] = relationship(back_populates="line_items")


class Document(Base):
    """Encrypted off-chain document metadata and integrity hashes."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    invoice_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=True, index=True
    )
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(
        String(128), nullable=False, default="application/pdf"
    )
    encrypted_path: Mapped[str] = mapped_column(String(512), nullable=False)
    wrapped_dek: Mapped[str] = mapped_column(Text, nullable=False)
    nonce: Mapped[str] = mapped_column(Text, nullable=False)
    key_nonce: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    perceptual_hash: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pdf_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    uploaded_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    invoice: Mapped[Invoice | None] = relationship(back_populates="documents")


class VerificationResult(Base):
    """Deterministic verification rule outcome for an invoice."""

    __tablename__ = "verification_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    check_name: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    invoice: Mapped[Invoice] = relationship(back_populates="verification_results")


class BuyerConfirmation(Base):
    """Signed confirmation link state and buyer accept/dispute response."""

    __tablename__ = "buyer_confirmations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    token_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    invoice: Mapped[Invoice] = relationship(back_populates="confirmation")


class Offer(Base):
    """Explainable risk scorecard output and financing offer terms."""

    __tablename__ = "offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    invoice_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("invoices.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    trust_score: Mapped[float] = mapped_column(Float, nullable=False)
    tier: Mapped[str] = mapped_column(String(16), nullable=False)
    advance_rate: Mapped[float] = mapped_column(Float, nullable=False)
    fee_rate: Mapped[float] = mapped_column(Float, nullable=False)
    expected_loss: Mapped[float] = mapped_column(Float, nullable=False)
    pd: Mapped[float] = mapped_column(Float, nullable=False)
    lgd: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    reason_codes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    narrative: Mapped[str] = mapped_column(Text, nullable=False)
    narrative_source: Mapped[str] = mapped_column(String(32), nullable=False, default="template")
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    invoice: Mapped[Invoice] = relationship(back_populates="offer")


class BuyerHistory(Base):
    """Synthetic buyer payment behavior metrics used in risk scoring."""

    __tablename__ = "buyer_histories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    buyer_tax_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    buyer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    avg_days_beyond_terms: Mapped[float] = mapped_column(Float, nullable=False)
    dispute_rate: Mapped[float] = mapped_column(Float, nullable=False)
    concentration: Mapped[float] = mapped_column(Float, nullable=False)
    total_invoices: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_invoice_amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
