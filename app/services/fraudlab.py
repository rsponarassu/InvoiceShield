"""Fraud Lab service evaluating clean & synthetic attack cases through the real pipeline."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser
from app.ledger.base import LedgerBackend
from app.ledger.factory import get_ledger_backend
from app.models.ledger import FraudLabRun
from app.models.user import User
from app.schemas.auth import UserRole
from app.schemas.invoice import InvoiceStatus
from app.services.invoices import (
    finance_invoice,
    generate_or_get_offer,
    issue_confirmation_link,
    submit_buyer_confirmation,
    submit_invoice,
)
from samples.generate import SampleDocumentSpec, SampleLineItem, generate_variant


def _is_detected_as_fraud(inv_status: str, dup_status: str | None, offer_tier: str | None) -> bool:
    """Determine whether the pipeline flagged or rejected a submitted attack case."""
    if inv_status in {InvoiceStatus.FLAGGED.value, InvoiceStatus.REJECTED.value}:
        return True
    if dup_status in {"exact_duplicate", "possible_duplicate"}:
        return True
    return offer_tier == "REJECT"


def _ensure_fraudlab_user(
    db: Session, user_id: str, role: UserRole, account_id: str
) -> AuthenticatedUser:
    """Ensure synthetic Fraud Lab user exists in DB to satisfy foreign keys."""
    email = f"{account_id}@invoiceshield.local"
    existing = db.scalar(select(User).where(User.id == user_id))
    if existing is None:
        db.add(
            User(
                id=user_id,
                email=email,
                name=f"FraudLab {role.value.title()} ({account_id})",
                role=role.value,
                account_id=account_id,
                organization_id=None,
            )
        )
        db.flush()
    return AuthenticatedUser(
        user_id=user_id,
        role=role,
        organization_id=None,
        account_id=account_id,
        email=email,
    )


def run_fraud_lab(
    db: Session,
    *,
    settings: Settings | None = None,
    ledger: LedgerBackend | None = None,
) -> FraudLabRun:
    """Run synthetic clean and attack cases through the real pipeline and compute metrics."""
    cfg = settings or get_settings()
    active_ledger = ledger or get_ledger_backend(db, cfg)

    sup_1 = _ensure_fraudlab_user(db, "fraudlab-supplier-1", UserRole.SUPPLIER, "fraudlab-sup-1")
    sup_2 = _ensure_fraudlab_user(db, "fraudlab-supplier-2", UserRole.SUPPLIER, "fraudlab-sup-2")
    lender_a = _ensure_fraudlab_user(db, "fraudlab-lender-a", UserRole.LENDER, "fraudlab-lender-a")

    run_tag = uuid4().hex[:6].upper()
    cases: list[dict[str, Any]] = []

    # 1. Clean baseline invoices (distinct products & parties so clean controls don't collide)
    clean_specs = [
        SampleDocumentSpec(
            invoice_number=f"FL-CLEAN-{run_tag}-1",
            po_reference=f"PO-FL-{run_tag}-1",
            dr_number=f"DR-FL-{run_tag}-1",
            supplier_name="Nava Steel Fasteners LLP",
            supplier_tax_id="27AAACN1111A1Z5",
            buyer_name="Metro Retail Chains Pvt Ltd",
            buyer_tax_id="27AABCM4321D1Z9",
            line_items=(
                SampleLineItem("Stainless Hex Bolt M12 Box", 40, 620.00, 0.18),
                SampleLineItem("Spring Lock Washer Pack", 30, 180.00, 0.18),
            ),
        ),
        SampleDocumentSpec(
            invoice_number=f"FL-CLEAN-{run_tag}-2",
            po_reference=f"PO-FL-{run_tag}-2",
            dr_number=f"DR-FL-{run_tag}-2",
            supplier_name="Deccan Copper Conductors Ltd",
            supplier_tax_id="29AAACD2222B1Z3",
            buyer_name="Eastern Logistics Corp",
            buyer_tax_id="07AABCE8765K1Z4",
            line_items=(
                SampleLineItem("Electrolytic Copper Busbar 2m", 15, 2400.00, 0.18),
            ),
        ),
    ]

    anchored_spec = clean_specs[0]
    for idx, spec in enumerate(clean_specs, start=1):
        triplet = generate_variant("clean", spec)
        inv = submit_invoice(
            db,
            user=sup_1,
            invoice_bytes=triplet.invoice_pdf,
            invoice_filename=f"clean_{idx}.pdf",
            po_bytes=triplet.po_pdf,
            po_filename=f"clean_po_{idx}.pdf",
            dr_bytes=triplet.delivery_receipt_pdf,
            dr_filename=f"clean_dr_{idx}.pdf",
            settings=cfg,
            ledger=active_ledger,
        )
        token, _ = issue_confirmation_link(db, invoice_id=inv.id, actor=sup_1, settings=cfg)
        submit_buyer_confirmation(
            db, token=token, decision="accepted", settings=cfg, ledger=active_ledger
        )
        offer = generate_or_get_offer(db, invoice_id=inv.id, settings=cfg, ledger=active_ledger)
        db.refresh(inv)
        if idx == 1:
            # Finance the first clean invoice so double-financing attack can target it
            finance_invoice(
                db, invoice_id=inv.id, lender=lender_a, settings=cfg, ledger=active_ledger
            )
            db.refresh(inv)

        flagged = _is_detected_as_fraud(inv.status, inv.duplicate_status, offer.tier)
        cases.append(
            {
                "case_id": f"clean_{idx}",
                "attack_type": "clean",
                "expected_fraud": False,
                "detected": flagged,
                "invoice_status": inv.status,
                "duplicate_status": inv.duplicate_status,
                "offer_tier": offer.tier,
            }
        )

    # 2. Attack variants
    attack_specs: list[tuple[str, SampleDocumentSpec, AuthenticatedUser]] = [
        ("exact_duplicate", anchored_spec, sup_1),
        ("near_duplicate", anchored_spec, sup_1),
        (
            "inflated_amount",
            SampleDocumentSpec(
                invoice_number=f"FL-ATK-INF-{run_tag}",
                po_reference=f"PO-FL-INF-{run_tag}",
                dr_number=f"DR-FL-INF-{run_tag}",
            ),
            sup_1,
        ),
        (
            "missing_delivery_receipt",
            SampleDocumentSpec(
                invoice_number=f"FL-ATK-MDR-{run_tag}",
                po_reference=f"PO-FL-MDR-{run_tag}",
                dr_number=f"DR-FL-MDR-{run_tag}",
            ),
            sup_1,
        ),
        (
            "forged_po_supplier",
            SampleDocumentSpec(
                invoice_number=f"FL-ATK-FPO-{run_tag}",
                po_reference=f"PO-FL-FPO-{run_tag}",
                dr_number=f"DR-FL-FPO-{run_tag}",
            ),
            sup_1,
        ),
        (
            "edited_pdf_metadata",
            SampleDocumentSpec(
                invoice_number=f"FL-ATK-META-{run_tag}",
                po_reference=f"PO-FL-META-{run_tag}",
                dr_number=f"DR-FL-META-{run_tag}",
            ),
            sup_1,
        ),
        ("double_financing_resubmission", anchored_spec, sup_2),
    ]

    for attack_type, spec, submitter in attack_specs:
        variant_name = (
            "exact_duplicate"
            if attack_type == "double_financing_resubmission"
            else attack_type
        )
        triplet = generate_variant(variant_name, spec)
        inv = submit_invoice(
            db,
            user=submitter,
            invoice_bytes=triplet.invoice_pdf,
            invoice_filename=f"{attack_type}.pdf",
            po_bytes=triplet.po_pdf,
            po_filename=f"{attack_type}_po.pdf" if triplet.po_pdf else None,
            dr_bytes=triplet.delivery_receipt_pdf,
            dr_filename=f"{attack_type}_dr.pdf" if triplet.delivery_receipt_pdf else None,
            settings=cfg,
            ledger=active_ledger,
        )
        detected = _is_detected_as_fraud(inv.status, inv.duplicate_status, None)
        cases.append(
            {
                "case_id": attack_type,
                "attack_type": attack_type,
                "expected_fraud": True,
                "detected": detected,
                "invoice_status": inv.status,
                "duplicate_status": inv.duplicate_status,
                "duplicate_details": inv.duplicate_details,
            }
        )

    tp = sum(1 for c in cases if c["expected_fraud"] and c["detected"])
    fp = sum(1 for c in cases if not c["expected_fraud"] and c["detected"])
    fn = sum(1 for c in cases if c["expected_fraud"] and not c["detected"])
    tn = sum(1 for c in cases if not c["expected_fraud"] and not c["detected"])

    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 1.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 1.0

    per_attack: dict[str, dict[str, Any]] = {}
    for c in cases:
        if not c["expected_fraud"]:
            continue
        atk = c["attack_type"]
        entry = per_attack.setdefault(atk, {"total": 0, "detected": 0, "detection_rate": 0.0})
        entry["total"] += 1
        if c["detected"]:
            entry["detected"] += 1
        entry["detection_rate"] = round(entry["detected"] / entry["total"], 4)

    summary = {
        "dataset_label": "synthetic set",
        "simulated": True,
        "total_cases": len(cases),
        "clean_cases": tn + fp,
        "attack_cases": tp + fn,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "true_negatives": tn,
        "precision": precision,
        "recall": recall,
        "per_attack_detection": per_attack,
    }

    run = FraudLabRun(
        id=str(uuid4()),
        status="completed",
        summary=summary,
        cases=cases,
        simulated=True,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def get_fraud_lab_run(db: Session, run_id: str) -> FraudLabRun | None:
    """Retrieve a FraudLabRun by ID."""
    return db.scalar(select(FraudLabRun).where(FraudLabRun.id == run_id))


def get_latest_fraud_lab_run(db: Session) -> FraudLabRun | None:
    """Retrieve the most recent FraudLabRun if any exists."""
    return db.scalar(select(FraudLabRun).order_by(FraudLabRun.created_at.desc()).limit(1))
