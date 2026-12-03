"""Database seed and demo reset service."""

from __future__ import annotations

import shutil
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.anomaly import AnomalyDetector
from app.ai.xgb_risk import AdvisoryXgbRiskModel
from app.core.config import Settings, get_settings
from app.core.database import init_db
from app.models.invoice import (
    BuyerConfirmation,
    BuyerHistory,
    Document,
    Invoice,
    InvoiceLineItem,
    Offer,
    VerificationResult,
)
from app.models.ledger import AnchorBatch, AuditEvent, FraudLabRun, Lien
from app.models.user import Organization, User

SEED_ORGS = [
    ("Apex Precision Components Pvt Ltd", "27AAACS1234F1Z5", "supplier"),
    ("Bharat Heavy Manufacturing Ltd", "29AABCB5678G1Z2", "buyer"),
    ("Horizon Working Capital Bank", "27AABCL9012H1Z8", "lender"),
    ("Meridian Trade Credit Fund", "27AABCL9013H1Z7", "lender"),
    ("Veritas Trade Audit LLP", "27AAACA3456K1Z1", "auditor"),
]

SEED_USERS = [
    ("supplier+default@invoiceshield.local", "Demo Supplier (default)", "supplier", "default", 0),
    (
        "supplier+supplier-2@invoiceshield.local",
        "Demo Supplier (supplier-2)",
        "supplier",
        "supplier-2",
        0,
    ),
    ("buyer+default@invoiceshield.local", "Demo Buyer (default)", "buyer", "default", 1),
    ("lender+lender-a@invoiceshield.local", "Demo Lender (lender-a)", "lender", "lender-a", 2),
    ("lender+lender-b@invoiceshield.local", "Demo Lender (lender-b)", "lender", "lender-b", 3),
    ("auditor+default@invoiceshield.local", "Demo Auditor (default)", "auditor", "default", 4),
]

SEED_BUYER_HISTORIES = [
    ("29AABCB5678G1Z2", "Bharat Heavy Manufacturing Ltd", 3.5, 0.015, 0.22, 48, 2500000),
    ("27AABCM4321D1Z9", "Metro Retail Chains Pvt Ltd", 9.0, 0.04, 0.35, 30, 1800000),
    ("07AABCE8765K1Z4", "Eastern Logistics Corp", 22.0, 0.12, 0.65, 12, 4200000),
]


def seed_database(db: Session, settings: Settings | None = None) -> dict[str, Any]:
    """Populate synthetic orgs, users, buyer histories, and train the anomaly model."""
    cfg = settings or get_settings()
    init_db(db.get_bind())

    orgs: list[Organization] = []
    for name, tax_id, org_type in SEED_ORGS:
        org = db.scalar(select(Organization).where(Organization.name == name))
        if org is None:
            org = Organization(name=name, tax_id=tax_id, org_type=org_type)
            db.add(org)
            db.flush()
        orgs.append(org)

    users_created = 0
    for email, name, role, account_id, org_idx in SEED_USERS:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is None:
            db.add(
                User(
                    email=email,
                    name=name,
                    role=role,
                    account_id=account_id,
                    organization_id=orgs[org_idx].id,
                )
            )
            users_created += 1

    histories_created = 0
    for tax_id, buyer_name, dbt, dispute_rate, conc, total_inv, avg_minor in SEED_BUYER_HISTORIES:
        bh = db.scalar(select(BuyerHistory).where(BuyerHistory.buyer_tax_id == tax_id))
        if bh is None:
            db.add(
                BuyerHistory(
                    buyer_tax_id=tax_id,
                    buyer_name=buyer_name,
                    avg_days_beyond_terms=dbt,
                    dispute_rate=dispute_rate,
                    concentration=conc,
                    total_invoices=total_inv,
                    avg_invoice_amount_minor=avg_minor,
                    simulated=True,
                )
            )
            histories_created += 1

    detector = AnomalyDetector.train_synthetic(seed=42)
    detector.save(cfg.model_path)
    xgb_model = AdvisoryXgbRiskModel.train_synthetic(seed=42)
    xgb_model.save(cfg.xgb_model_path)
    db.commit()

    return {
        "seeded": True,
        "simulated": True,
        "organizations": len(orgs),
        "users_created": users_created,
        "buyer_histories_created": histories_created,
        "anomaly_model_path": str(cfg.model_path),
        "xgb_model_path": str(cfg.xgb_model_path),
    }


def reset_demo_state(db: Session, settings: Settings | None = None) -> dict[str, Any]:
    """Clear transactional demo tables and encrypted storage blobs cleanly."""
    cfg = settings or get_settings()
    for model in (
        Offer,
        BuyerConfirmation,
        VerificationResult,
        Document,
        InvoiceLineItem,
        Lien,
        AuditEvent,
        AnchorBatch,
        FraudLabRun,
        Invoice,
        BuyerHistory,
        User,
        Organization,
    ):
        db.execute(delete(model))
    db.commit()

    if cfg.storage_dir.exists():
        for item in cfg.storage_dir.iterdir():
            if item.is_file() and item.suffix == ".enc":
                item.unlink(missing_ok=True)
            elif item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
    cfg.storage_dir.mkdir(parents=True, exist_ok=True)

    return {"reset": True, "storage_cleared": True}
