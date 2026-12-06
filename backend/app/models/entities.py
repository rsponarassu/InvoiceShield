from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    tax_id: Mapped[str] = mapped_column(String(15), nullable=False, index=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    supplier_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"), nullable=True)
    buyer_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"), nullable=True)
    supplier_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    supplier_tax_id: Mapped[str | None] = mapped_column(String(15), nullable=True)
    buyer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    buyer_tax_id: Mapped[str | None] = mapped_column(String(15), nullable=True)
    invoice_number: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="SUBMITTED")
    extraction_confidence: Mapped[str] = mapped_column(String(10), nullable=False, default="low")
    extraction_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    extraction_errors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class DemoSeed(Base):
    __tablename__ = "demo_seed_records"

    seed_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(
        ForeignKey("invoices.id"), nullable=False, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str | None] = mapped_column(ForeignKey("invoices.id"), nullable=True)
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(
        String(100), nullable=False, default="application/pdf"
    )
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    encrypted_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    wrapped_key: Mapped[str] = mapped_column(Text, nullable=False)
    wrap_nonce: Mapped[str] = mapped_column(String(32), nullable=False)


class VerificationResult(Base):
    __tablename__ = "verification_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), nullable=False, index=True)
    check_name: Mapped[str] = mapped_column(String(80), nullable=False)
    outcome: Mapped[str] = mapped_column(String(10), nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evidence: Mapped[str] = mapped_column(Text, nullable=False, default="")


class BuyerConfirmation(Base):
    __tablename__ = "buyer_confirmations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), nullable=False, unique=True)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConfirmationLink(Base):
    __tablename__ = "confirmation_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(
        ForeignKey("invoices.id"), nullable=False, unique=True, index=True
    )
    nonce_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Fingerprint(Base):
    __tablename__ = "fingerprints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), nullable=False, unique=True)
    commitment: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)


class FileFingerprint(Base):
    __tablename__ = "file_fingerprints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(
        ForeignKey("invoices.id"), nullable=False, unique=True, index=True
    )
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    perceptual_hash: Mapped[str | None] = mapped_column(String(16), nullable=True)
    exact_duplicate_invoice_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoices.id"), nullable=True
    )
    near_duplicate_invoice_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoices.id"), nullable=True
    )
    similarity: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)


class Lien(Base):
    __tablename__ = "liens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    commitment: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    lender_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)


class Offer(Base):
    __tablename__ = "offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), nullable=False, unique=True)
    trust_score: Mapped[int] = mapped_column(Integer, nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    advance_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    fee: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    reason_codes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(
        ForeignKey("invoices.id"), nullable=False, unique=True, index=True
    )
    profile_version: Mapped[str] = mapped_column(String(30), nullable=False)
    trust_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    score_status: Mapped[str] = mapped_column(String(20), nullable=False)
    coverage: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    confidence_score: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence_label: Mapped[str] = mapped_column(String(10), nullable=False)
    dimensions: Mapped[str] = mapped_column(Text, nullable=False)
    reason_codes: Mapped[str] = mapped_column(Text, nullable=False)
    probability_of_default: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    loss_given_default: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    expected_loss: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    source_label: Mapped[str] = mapped_column(String(30), nullable=False, default="Simulated")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str | None] = mapped_column(
        ForeignKey("invoices.id"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    batch_id: Mapped[str | None] = mapped_column(
        ForeignKey("anchor_batches.id"), nullable=True, index=True
    )
    payload: Mapped[str | None] = mapped_column(Text, nullable=True)


class AnchorBatch(Base):
    __tablename__ = "anchor_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    merkle_root: Mapped[str] = mapped_column(String(64), nullable=False)
    anchored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tx_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)


class FraudLabRun(Base):
    __tablename__ = "fraudlab_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    result: Mapped[dict] = mapped_column(JSON, nullable=False)
