"""Core invoice workflow coordinating extraction, verification, dedup, risk, liens, and audit."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.anomaly import AnomalyDetector
from app.ai.explain import build_narrative
from app.ai.extraction import ExtractionError, get_extractor, parse_support_document
from app.ai.xgb_risk import AdvisoryXgbRiskModel
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import AuthenticatedUser
from app.engines.audit import append_audit_event
from app.engines.fingerprint import (
    ExistingInvoiceCandidate,
    assess_duplicates,
    fingerprint_from_canonical,
    to_minor_units,
)
from app.engines.risk import BuyerHistoryMetrics, evaluate_risk
from app.engines.verification import CheckResult, run_all_verification_checks
from app.ledger.base import AlreadyFinancedError, InvalidLienTransitionError, LedgerBackend
from app.ledger.factory import get_ledger_backend
from app.models.invoice import (
    BuyerConfirmation,
    BuyerHistory,
    Invoice,
    InvoiceLineItem,
    Offer,
    VerificationResult,
)
from app.models.user import Organization, User
from app.schemas.invoice import (
    BuyerConfirmationOut,
    CanonicalInvoice,
    DocumentOut,
    InvoiceDetailOut,
    InvoiceStatus,
    InvoiceSummaryOut,
    OfferOut,
    ReasonCodeOut,
    ShapAttributionOut,
    VerificationOutcome,
    VerificationResultOut,
    VerificationSeverity,
)
from app.services.confirmation import create_confirmation_token, verify_confirmation_token
from app.services.documents import store_encrypted_document

ALLOWED_TRANSITIONS: dict[InvoiceStatus, set[InvoiceStatus]] = {
    InvoiceStatus.SUBMITTED: {
        InvoiceStatus.VERIFIED,
        InvoiceStatus.FLAGGED,
        InvoiceStatus.REJECTED,
    },
    InvoiceStatus.VERIFIED: {InvoiceStatus.CONFIRMED, InvoiceStatus.REJECTED},
    InvoiceStatus.FLAGGED: {InvoiceStatus.CONFIRMED, InvoiceStatus.REJECTED},
    InvoiceStatus.CONFIRMED: {InvoiceStatus.OFFERED, InvoiceStatus.REJECTED},
    InvoiceStatus.OFFERED: {InvoiceStatus.FINANCED, InvoiceStatus.REJECTED},
    InvoiceStatus.FINANCED: {InvoiceStatus.SETTLED, InvoiceStatus.DISPUTED},
    InvoiceStatus.SETTLED: set(),
    InvoiceStatus.DISPUTED: set(),
    InvoiceStatus.REJECTED: set(),
}


def transition_status(
    invoice: Invoice,
    target: InvoiceStatus,
    *,
    reason: str,
    actor_id: str | None = None,
) -> None:
    """Enforce invoice state machine and record status history entry."""
    current = InvoiceStatus(invoice.status)
    if target not in ALLOWED_TRANSITIONS[current]:
        raise AppError(
            code="ILLEGAL_STATUS_TRANSITION",
            message=f"Cannot transition invoice from {current.value} to {target.value}",
            status_code=status.HTTP_409_CONFLICT,
            details={"current_status": current.value, "target_status": target.value},
        )
    now_iso = datetime.now(UTC).isoformat()
    history = list(invoice.status_history or [])
    history.append(
        {
            "from": current.value,
            "to": target.value,
            "at": now_iso,
            "reason": reason,
            "actor_id": actor_id,
        }
    )
    invoice.status = target.value
    invoice.status_history = history


def _load_existing_candidates(db: Session) -> list[ExistingInvoiceCandidate]:
    """Load existing invoices with line items and primary document hashes for dedup."""
    invoices = list(db.scalars(select(Invoice)))
    candidates: list[ExistingInvoiceCandidate] = []
    for inv in invoices:
        inv_doc = next((d for d in inv.documents if d.doc_type == "invoice"), None)
        concat_desc = " | ".join(
            li.description for li in sorted(inv.line_items, key=lambda x: x.line_index)
        )
        candidates.append(
            ExistingInvoiceCandidate(
                invoice_id=inv.id,
                fingerprint=inv.fingerprint,
                supplier_tax_id=inv.supplier_tax_id,
                buyer_tax_id=inv.buyer_tax_id,
                invoice_number=inv.invoice_number,
                total_minor=inv.total_minor,
                concat_descriptions=concat_desc,
                doc_sha256=inv_doc.sha256 if inv_doc else None,
                doc_dhash=inv_doc.perceptual_hash if inv_doc else None,
            )
        )
    return candidates


def submit_invoice(
    db: Session,
    *,
    user: AuthenticatedUser,
    invoice_bytes: bytes,
    invoice_filename: str,
    po_bytes: bytes | None = None,
    po_filename: str | None = None,
    dr_bytes: bytes | None = None,
    dr_filename: str | None = None,
    settings: Settings | None = None,
    ledger: LedgerBackend | None = None,
) -> Invoice:
    """Ingest, encrypt, extract, verify, fingerprint, dedup, and audit an invoice upload."""
    cfg = settings or get_settings()
    active_ledger = ledger or get_ledger_backend(db, cfg)

    extractor = get_extractor(cfg)
    try:
        canonical = extractor.extract(invoice_bytes)
        po_data = parse_support_document(po_bytes, "po") if po_bytes else None
        dr_data = parse_support_document(dr_bytes, "delivery_receipt") if dr_bytes else None
    except ExtractionError as exc:
        raise AppError(
            code="EXTRACTION_FAILED",
            message=str(exc),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc

    inv_id = str(uuid4())
    now_iso = datetime.now(UTC).isoformat()
    fingerprint = fingerprint_from_canonical(canonical, cfg.fingerprint_pepper)

    db_user = db.scalar(select(User).where(User.id == user.user_id))
    db_org = (
        db.scalar(select(Organization).where(Organization.id == user.organization_id))
        if user.organization_id
        else None
    )
    safe_user_id = db_user.id if db_user else None

    invoice = Invoice(
        id=inv_id,
        supplier_org_id=db_org.id if db_org else None,
        submitted_by_user_id=safe_user_id,
        invoice_number=canonical.invoice_number,
        invoice_date=canonical.invoice_date,
        due_date=canonical.due_date,
        currency=canonical.currency,
        supplier_name=canonical.supplier.name,
        supplier_tax_id=canonical.supplier.tax_id,
        buyer_name=canonical.buyer.name,
        buyer_tax_id=canonical.buyer.tax_id,
        po_reference=canonical.po_reference,
        subtotal_minor=to_minor_units(canonical.subtotal),
        tax_total_minor=to_minor_units(canonical.tax_total),
        total_minor=to_minor_units(canonical.total),
        extraction_confidence=canonical.extraction_confidence,
        extraction_method=canonical.extraction_method,
        canonical_json=canonical.model_dump(),
        status=InvoiceStatus.SUBMITTED.value,
        status_history=[
            {
                "from": None,
                "to": InvoiceStatus.SUBMITTED.value,
                "at": now_iso,
                "reason": "Invoice submitted",
                "actor_id": user.user_id,
            }
        ],
        fingerprint=fingerprint,
    )
    db.add(invoice)
    db.flush()

    for idx, item in enumerate(canonical.line_items):
        db.add(
            InvoiceLineItem(
                invoice_id=inv_id,
                line_index=idx,
                description=item.description,
                quantity=item.quantity,
                unit_price_minor=to_minor_units(item.unit_price),
                tax_rate=item.tax_rate,
                amount_minor=to_minor_units(item.amount),
            )
        )

    inv_doc = store_encrypted_document(
        db,
        invoice_id=inv_id,
        doc_type="invoice",
        filename=invoice_filename,
        content_type="application/pdf",
        raw_bytes=invoice_bytes,
        uploaded_by_user_id=safe_user_id,
        settings=cfg,
    )
    if po_bytes:
        store_encrypted_document(
            db,
            invoice_id=inv_id,
            doc_type="po",
            filename=po_filename or "po.pdf",
            content_type="application/pdf",
            raw_bytes=po_bytes,
            uploaded_by_user_id=safe_user_id,
            settings=cfg,
        )
    if dr_bytes:
        store_encrypted_document(
            db,
            invoice_id=inv_id,
            doc_type="delivery_receipt",
            filename=dr_filename or "delivery_receipt.pdf",
            content_type="application/pdf",
            raw_bytes=dr_bytes,
            uploaded_by_user_id=safe_user_id,
            settings=cfg,
        )

    append_audit_event(
        db,
        invoice_id=inv_id,
        event_type="INVOICE_SUBMITTED",
        payload={
            "invoice_id": inv_id,
            "invoice_number": canonical.invoice_number,
            "fingerprint": fingerprint,
            "total": canonical.total,
            "currency": canonical.currency,
            "actor_id": user.user_id,
        },
    )

    # Verification checks (M2)
    checks = run_all_verification_checks(
        invoice=canonical,
        invoice_pdf_bytes=invoice_bytes,
        po_data=po_data,
        dr_data=dr_data,
        tolerance_pct=cfg.verification_tolerance_pct,
    )
    for chk in checks:
        db.add(
            VerificationResult(
                invoice_id=inv_id,
                check_name=chk.check_name,
                outcome=chk.outcome.value,
                severity=chk.severity.value,
                weight=chk.weight,
                evidence=chk.evidence,
                simulated=chk.simulated,
            )
        )

    # Dedup & Lien check (M3)
    candidates = _load_existing_candidates(db)
    dedup = assess_duplicates(
        invoice=canonical,
        fingerprint=fingerprint,
        doc_sha256=inv_doc.sha256,
        doc_dhash=inv_doc.perceptual_hash,
        candidates=candidates,
        self_invoice_id=inv_id,
    )
    lien_status = active_ledger.check_lien(fingerprint)

    invoice.duplicate_status = dedup.status
    invoice.duplicate_details = {
        "matched_invoice_id": dedup.matched_invoice_id,
        "similarity_score": dedup.similarity_score,
        "reasons": dedup.reasons,
        "lien_state": lien_status.state.value,
        **dedup.details,
    }

    has_check_issues = any(c.outcome != VerificationOutcome.PASS for c in checks)
    has_dup_or_lien = dedup.status != "none" or lien_status.state.value != "NONE"

    if has_check_issues or has_dup_or_lien:
        reasons: list[str] = []
        if has_check_issues:
            failed = [c.check_name for c in checks if c.outcome != VerificationOutcome.PASS]
            reasons.append(f"Verification issues: {', '.join(failed)}")
        if dedup.status != "none":
            reasons.append(f"Duplicate status: {dedup.status}")
        if lien_status.state.value != "NONE":
            reasons.append(f"Existing lien state: {lien_status.state.value}")
        reason_str = "; ".join(reasons)
        transition_status(
            invoice,
            InvoiceStatus.FLAGGED,
            reason=reason_str,
            actor_id=user.user_id,
        )
        append_audit_event(
            db,
            invoice_id=inv_id,
            event_type="INVOICE_FLAGGED",
            payload={
                "invoice_id": inv_id,
                "reasons": reasons,
                "duplicate_status": dedup.status,
                "lien_state": lien_status.state.value,
            },
        )
    else:
        transition_status(
            invoice,
            InvoiceStatus.VERIFIED,
            reason="All verification checks passed with no duplicates or liens",
            actor_id=user.user_id,
        )
        append_audit_event(
            db,
            invoice_id=inv_id,
            event_type="INVOICE_VERIFIED",
            payload={"invoice_id": inv_id, "fingerprint": fingerprint},
        )

    db.commit()
    db.refresh(invoice)
    return invoice


def get_invoice_or_404(db: Session, invoice_id: str) -> Invoice:
    """Fetch an Invoice by ID or raise 404 AppError."""
    inv = db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if inv is None:
        raise AppError(
            code="INVOICE_NOT_FOUND",
            message=f"Invoice '{invoice_id}' was not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return inv


def issue_confirmation_link(
    db: Session,
    *,
    invoice_id: str,
    actor: AuthenticatedUser,
    settings: Settings | None = None,
) -> tuple[str, str]:
    """Create or return a signed buyer confirmation token and relative URL."""
    cfg = settings or get_settings()
    inv = get_invoice_or_404(db, invoice_id)
    if InvoiceStatus(inv.status) not in {
        InvoiceStatus.VERIFIED,
        InvoiceStatus.FLAGGED,
        InvoiceStatus.CONFIRMED,
        InvoiceStatus.OFFERED,
    }:
        raise AppError(
            code="ILLEGAL_STATUS_TRANSITION",
            message=f"Cannot issue confirmation link for invoice in status {inv.status}",
            status_code=status.HTTP_409_CONFLICT,
        )

    existing = db.scalar(select(BuyerConfirmation).where(BuyerConfirmation.invoice_id == inv.id))
    if existing is None:
        existing = BuyerConfirmation(
            invoice_id=inv.id,
            token_id=str(uuid4()),
            decision="pending",
        )
        db.add(existing)
        db.flush()

    token = create_confirmation_token(
        invoice_id=inv.id,
        token_id=existing.token_id,
        settings=cfg,
    )
    append_audit_event(
        db,
        invoice_id=inv.id,
        event_type="CONFIRMATION_LINK_ISSUED",
        payload={"invoice_id": inv.id, "actor_id": actor.user_id},
    )
    db.commit()
    return token, f"/confirm/{token}"


def get_confirmation_context(
    db: Session,
    *,
    token: str,
    settings: Settings | None = None,
) -> tuple[Invoice, BuyerConfirmation]:
    """Resolve signed confirmation token into Invoice and BuyerConfirmation."""
    claims = verify_confirmation_token(token, settings=settings)
    inv = get_invoice_or_404(db, str(claims["invoice_id"]))
    conf = db.scalar(
        select(BuyerConfirmation).where(
            BuyerConfirmation.invoice_id == inv.id,
            BuyerConfirmation.token_id == str(claims["token_id"]),
        )
    )
    if conf is None:
        raise AppError(
            code="CONFIRMATION_NOT_FOUND",
            message="Confirmation record not found for token",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return inv, conf


def submit_buyer_confirmation(
    db: Session,
    *,
    token: str,
    decision: str,
    comment: str | None = None,
    settings: Settings | None = None,
    ledger: LedgerBackend | None = None,
) -> tuple[Invoice, BuyerConfirmation]:
    """Process buyer accept/dispute action via signed confirmation token."""
    if decision not in {"accepted", "disputed"}:
        raise AppError(
            code="INVALID_DECISION",
            message="Decision must be 'accepted' or 'disputed'",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    inv, conf = get_confirmation_context(db, token=token, settings=settings)
    if conf.decision != "pending":
        raise AppError(
            code="CONFIRMATION_ALREADY_RECORDED",
            message=f"Buyer already recorded decision '{conf.decision}'",
            status_code=status.HTTP_409_CONFLICT,
        )

    now = datetime.now(UTC)
    conf.decision = decision
    conf.comment = comment
    conf.responded_at = now

    if decision == "accepted":
        transition_status(
            inv,
            InvoiceStatus.CONFIRMED,
            reason="Buyer accepted invoice via signed confirmation link",
            actor_id="buyer-token",
        )
        append_audit_event(
            db,
            invoice_id=inv.id,
            event_type="BUYER_CONFIRMED",
            payload={"invoice_id": inv.id, "decision": "accepted", "comment": comment},
        )
    else:
        if inv.status == InvoiceStatus.FINANCED.value:
            active_ledger = ledger or get_ledger_backend(db, settings)
            if inv.fingerprint:
                active_ledger.dispute(inv.fingerprint)
            transition_status(
                inv,
                InvoiceStatus.DISPUTED,
                reason="Buyer disputed financed invoice via confirmation link",
                actor_id="buyer-token",
            )
        else:
            transition_status(
                inv,
                InvoiceStatus.REJECTED,
                reason="Buyer disputed invoice via confirmation link",
                actor_id="buyer-token",
            )
        append_audit_event(
            db,
            invoice_id=inv.id,
            event_type="BUYER_DISPUTED",
            payload={"invoice_id": inv.id, "decision": "disputed", "comment": comment},
        )

    db.commit()
    db.refresh(inv)
    db.refresh(conf)
    return inv, conf


def _load_buyer_history_metrics(
    db: Session, buyer_tax_id: str
) -> tuple[BuyerHistoryMetrics, float | None]:
    row = db.scalar(select(BuyerHistory).where(BuyerHistory.buyer_tax_id == buyer_tax_id))
    if row is None:
        return BuyerHistoryMetrics(simulated=True), None
    avg_amt = row.avg_invoice_amount_minor / 100.0 if row.avg_invoice_amount_minor > 0 else None
    return (
        BuyerHistoryMetrics(
            avg_days_beyond_terms=row.avg_days_beyond_terms,
            dispute_rate=row.dispute_rate,
            concentration=row.concentration,
            simulated=True,
        ),
        avg_amt,
    )


def generate_or_get_offer(
    db: Session,
    *,
    invoice_id: str,
    settings: Settings | None = None,
    ledger: LedgerBackend | None = None,
) -> Offer:
    """Evaluate risk scorecard & anomaly model to generate (or return) an Offer."""
    cfg = settings or get_settings()
    active_ledger = ledger or get_ledger_backend(db, cfg)
    inv = get_invoice_or_404(db, invoice_id)

    if inv.offer is not None:
        return inv.offer

    if InvoiceStatus(inv.status) not in {InvoiceStatus.CONFIRMED, InvoiceStatus.OFFERED}:
        raise AppError(
            code="ILLEGAL_STATUS_TRANSITION",
            message=f"Offer can only be generated from CONFIRMED status (current: {inv.status})",
            status_code=status.HTTP_409_CONFLICT,
            details={"current_status": inv.status},
        )

    canonical = CanonicalInvoice.model_validate(inv.canonical_json)
    checks = [
        CheckResult(
            check_name=vr.check_name,
            outcome=VerificationOutcome(vr.outcome),
            severity=VerificationSeverity(vr.severity),
            weight=vr.weight,
            evidence=vr.evidence,
            simulated=vr.simulated,
        )
        for vr in inv.verification_results
    ]
    buyer_metrics, avg_hist_amt = _load_buyer_history_metrics(db, inv.buyer_tax_id)
    detector = AnomalyDetector.load_or_train(cfg)
    anomaly_score = detector.score(canonical, avg_history_amount=avg_hist_amt)
    xgb_advisory = AdvisoryXgbRiskModel.load_or_train(cfg).explain(
        canonical, buyer_metrics, avg_history_amount=avg_hist_amt
    )

    lien_state = (
        active_ledger.check_lien(inv.fingerprint).state.value if inv.fingerprint else "NONE"
    )
    buyer_decision = inv.confirmation.decision if inv.confirmation else "pending"

    evaluation = evaluate_risk(
        invoice_total=canonical.total,
        checks=checks,
        duplicate_status=inv.duplicate_status or "none",
        lien_state=lien_state,
        buyer_decision=buyer_decision,
        buyer_history=buyer_metrics,
        anomaly_score=anomaly_score,
    )
    narrative, narrative_source = build_narrative(evaluation, cfg)

    rc_payload = [
        {
            "code": rc.code,
            "sentence": rc.sentence,
            "contribution": rc.contribution,
        }
        for rc in evaluation.reason_codes
    ]
    top_driver = max(xgb_advisory.attributions, key=lambda a: abs(a.shap_value))
    rc_payload.append(
        {
            "code": "XGBOOST_SHAP_ADVISORY",
            "sentence": (
                f"Advisory XGBoost PD={xgb_advisory.advisory_pd*100:.2f}% "
                f"(top SHAP driver: {top_driver.feature}={top_driver.shap_value:+.3f}; "
                "advisory only, simulated)."
            ),
            "contribution": 0.0,
            "metadata": {
                "advisory_pd_xgb": xgb_advisory.advisory_pd,
                "base_value": xgb_advisory.base_value,
                "shap_attributions": [
                    {
                        "feature": a.feature,
                        "value": a.value,
                        "shap_value": a.shap_value,
                    }
                    for a in xgb_advisory.attributions
                ],
                "simulated": True,
            },
        }
    )

    offer = Offer(
        invoice_id=inv.id,
        trust_score=evaluation.trust_score,
        tier=evaluation.tier,
        advance_rate=evaluation.advance_rate,
        fee_rate=evaluation.fee_rate,
        expected_loss=evaluation.expected_loss,
        pd=evaluation.pd,
        lgd=evaluation.lgd,
        anomaly_score=evaluation.anomaly_score,
        reason_codes=rc_payload,
        narrative=narrative,
        narrative_source=narrative_source,
        simulated=True,
    )
    db.add(offer)

    if evaluation.tier == "REJECT":
        transition_status(
            inv,
            InvoiceStatus.REJECTED,
            reason="Risk engine rejected invoice",
            actor_id="risk-engine",
        )
        append_audit_event(
            db,
            invoice_id=inv.id,
            event_type="OFFER_REJECTED",
            payload={
                "invoice_id": inv.id,
                "trust_score": evaluation.trust_score,
                "tier": evaluation.tier,
            },
        )
    else:
        transition_status(
            inv,
            InvoiceStatus.OFFERED,
            reason=f"Risk engine produced {evaluation.tier} offer",
            actor_id="risk-engine",
        )
        append_audit_event(
            db,
            invoice_id=inv.id,
            event_type="OFFER_GENERATED",
            payload={
                "invoice_id": inv.id,
                "trust_score": evaluation.trust_score,
                "tier": evaluation.tier,
                "advance_rate": evaluation.advance_rate,
            },
        )

    db.commit()
    db.refresh(offer)
    return offer


def finance_invoice(
    db: Session,
    *,
    invoice_id: str,
    lender: AuthenticatedUser,
    settings: Settings | None = None,
    ledger: LedgerBackend | None = None,
) -> Invoice:
    """Atomically finance an invoice via the privacy-preserving lien registry."""
    cfg = settings or get_settings()
    active_ledger = ledger or get_ledger_backend(db, cfg)
    inv = get_invoice_or_404(db, invoice_id)

    if inv.status == InvoiceStatus.CONFIRMED.value:
        offer = generate_or_get_offer(db, invoice_id=inv.id, settings=cfg, ledger=active_ledger)
        db.refresh(inv)
        if offer.tier == "REJECT":
            raise AppError(
                code="INVOICE_REJECTED",
                message="Invoice was rejected by risk rules and cannot be financed",
                status_code=status.HTTP_409_CONFLICT,
                details={"tier": offer.tier},
            )

    if inv.status == InvoiceStatus.FINANCED.value:
        # Attempt ledger check/call so error envelope matches double-financing semantics
        raise AppError(
            code="ALREADY_FINANCED",
            message="This invoice commitment is already financed in the lien registry.",
            status_code=status.HTTP_409_CONFLICT,
            details={"state": "FINANCED"},
        )

    if inv.status != InvoiceStatus.OFFERED.value:
        raise AppError(
            code="ILLEGAL_STATUS_TRANSITION",
            message=f"Cannot finance invoice from status {inv.status}",
            status_code=status.HTTP_409_CONFLICT,
            details={"current_status": inv.status},
        )

    if not inv.fingerprint:
        raise AppError(
            code="MISSING_FINGERPRINT",
            message="Invoice commitment fingerprint is missing",
            status_code=status.HTTP_409_CONFLICT,
        )

    try:
        active_ledger.finance(
            commitment=inv.fingerprint,
            lender_ref=lender.user_id,
            invoice_id=inv.id,
        )
    except AlreadyFinancedError as exc:
        append_audit_event(
            db,
            invoice_id=inv.id,
            event_type="DOUBLE_FINANCE_BLOCKED",
            payload={
                "invoice_id": inv.id,
                "commitment": inv.fingerprint,
                "state": exc.current_state.value,
            },
        )
        db.commit()
        raise AppError(
            code="ALREADY_FINANCED",
            message="This invoice commitment is already financed in the lien registry.",
            status_code=status.HTTP_409_CONFLICT,
            details={"state": exc.current_state.value},
        ) from exc

    transition_status(
        inv,
        InvoiceStatus.FINANCED,
        reason="Lien registered atomically and invoice financed",
        actor_id=lender.user_id,
    )
    append_audit_event(
        db,
        invoice_id=inv.id,
        event_type="INVOICE_FINANCED",
        payload={"invoice_id": inv.id, "commitment": inv.fingerprint},
    )
    db.commit()
    db.refresh(inv)
    return inv


def settle_invoice(
    db: Session,
    *,
    invoice_id: str,
    actor: AuthenticatedUser,
    settings: Settings | None = None,
    ledger: LedgerBackend | None = None,
) -> Invoice:
    """Settle a financed invoice and update the lien registry."""
    cfg = settings or get_settings()
    active_ledger = ledger or get_ledger_backend(db, cfg)
    inv = get_invoice_or_404(db, invoice_id)

    if inv.status != InvoiceStatus.FINANCED.value:
        raise AppError(
            code="ILLEGAL_STATUS_TRANSITION",
            message=f"Cannot settle invoice from status {inv.status}",
            status_code=status.HTTP_409_CONFLICT,
            details={"current_status": inv.status},
        )

    if inv.fingerprint:
        try:
            active_ledger.settle(inv.fingerprint)
        except InvalidLienTransitionError as exc:
            raise AppError(
                code="ILLEGAL_LIEN_TRANSITION",
                message=str(exc),
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

    transition_status(
        inv,
        InvoiceStatus.SETTLED,
        reason="Invoice settled",
        actor_id=actor.user_id,
    )
    append_audit_event(
        db,
        invoice_id=inv.id,
        event_type="INVOICE_SETTLED",
        payload={"invoice_id": inv.id, "commitment": inv.fingerprint},
    )
    db.commit()
    db.refresh(inv)
    return inv


def dispute_invoice(
    db: Session,
    *,
    invoice_id: str,
    actor: AuthenticatedUser,
    reason: str = "Disputed via API",
    settings: Settings | None = None,
    ledger: LedgerBackend | None = None,
) -> Invoice:
    """Dispute a financed invoice (-> DISPUTED) or pre-financed invoice (-> REJECTED)."""
    cfg = settings or get_settings()
    active_ledger = ledger or get_ledger_backend(db, cfg)
    inv = get_invoice_or_404(db, invoice_id)

    if inv.status == InvoiceStatus.FINANCED.value:
        if inv.fingerprint:
            try:
                active_ledger.dispute(inv.fingerprint)
            except InvalidLienTransitionError as exc:
                raise AppError(
                    code="ILLEGAL_LIEN_TRANSITION",
                    message=str(exc),
                    status_code=status.HTTP_409_CONFLICT,
                ) from exc
        transition_status(inv, InvoiceStatus.DISPUTED, reason=reason, actor_id=actor.user_id)
        event_type = "INVOICE_DISPUTED"
    else:
        transition_status(inv, InvoiceStatus.REJECTED, reason=reason, actor_id=actor.user_id)
        event_type = "INVOICE_DISPUTED_REJECTED"

    append_audit_event(
        db,
        invoice_id=inv.id,
        event_type=event_type,
        payload={"invoice_id": inv.id, "reason": reason},
    )
    db.commit()
    db.refresh(inv)
    return inv


def to_offer_out(offer: Offer) -> OfferOut:
    """Serialize ORM Offer into OfferOut."""
    advisory_pd_xgb: float | None = None
    shap_attrs: list[ShapAttributionOut] = []
    for rc in offer.reason_codes:
        meta = rc.get("metadata") or {}
        if rc.get("code") == "XGBOOST_SHAP_ADVISORY" and isinstance(meta, dict):
            advisory_pd_xgb = meta.get("advisory_pd_xgb")
            shap_attrs = [
                ShapAttributionOut(**item) for item in meta.get("shap_attributions", [])
            ]

    return OfferOut(
        id=offer.id,
        invoice_id=offer.invoice_id,
        trust_score=offer.trust_score,
        tier=offer.tier,  # type: ignore[arg-type]
        advance_rate=offer.advance_rate,
        fee_rate=offer.fee_rate,
        expected_loss=offer.expected_loss,
        pd=offer.pd,
        lgd=offer.lgd,
        anomaly_score=offer.anomaly_score,
        advisory_pd_xgb=advisory_pd_xgb,
        shap_attributions=shap_attrs,
        reason_codes=[ReasonCodeOut(**rc) for rc in offer.reason_codes],
        narrative=offer.narrative,
        narrative_source=offer.narrative_source,
        simulated=offer.simulated,
        created_at=offer.created_at,
    )


def to_invoice_detail(
    db: Session,
    inv: Invoice,
    *,
    ledger: LedgerBackend | None = None,
) -> InvoiceDetailOut:
    """Serialize ORM Invoice with documents, verification, confirmation, offer, and lien state."""
    active_ledger = ledger or get_ledger_backend(db)
    lien_state = (
        active_ledger.check_lien(inv.fingerprint).state.value if inv.fingerprint else "NONE"
    )
    canonical = CanonicalInvoice.model_validate(inv.canonical_json)
    return InvoiceDetailOut(
        id=inv.id,
        status=InvoiceStatus(inv.status),
        canonical=canonical,
        fingerprint=inv.fingerprint,
        duplicate_status=inv.duplicate_status,
        duplicate_details=inv.duplicate_details,
        status_history=list(inv.status_history or []),
        documents=[
            DocumentOut(
                id=d.id,
                doc_type=d.doc_type,
                filename=d.filename,
                sha256=d.sha256,
                perceptual_hash=d.perceptual_hash,
                created_at=d.created_at,
            )
            for d in inv.documents
        ],
        verification_results=[
            VerificationResultOut(
                check_name=vr.check_name,
                outcome=VerificationOutcome(vr.outcome),
                severity=VerificationSeverity(vr.severity),
                weight=vr.weight,
                evidence=vr.evidence,
                simulated=vr.simulated,
            )
            for vr in inv.verification_results
        ],
        confirmation=(
            BuyerConfirmationOut(
                decision=inv.confirmation.decision,  # type: ignore[arg-type]
                comment=inv.confirmation.comment,
                responded_at=inv.confirmation.responded_at,
            )
            if inv.confirmation
            else None
        ),
        offer=to_offer_out(inv.offer) if inv.offer else None,
        lien_state=lien_state,
        simulated_flags={
            "gstin_lookup": True,
            "buyer_payment_history": True,
            "erp_three_way_match": True,
            "risk_pd_lgd": True,
        },
        created_at=inv.created_at,
    )


def to_invoice_summary(inv: Invoice) -> InvoiceSummaryOut:
    """Serialize ORM Invoice to summary projection."""
    return InvoiceSummaryOut(
        id=inv.id,
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date,
        due_date=inv.due_date,
        currency=inv.currency,
        supplier_name=inv.supplier_name,
        supplier_tax_id=inv.supplier_tax_id,
        buyer_name=inv.buyer_name,
        buyer_tax_id=inv.buyer_tax_id,
        total=round(inv.total_minor / 100.0, 2),
        status=InvoiceStatus(inv.status),
        fingerprint=inv.fingerprint,
        duplicate_status=inv.duplicate_status,
        created_at=inv.created_at,
    )


def list_invoices(db: Session) -> list[Invoice]:
    """Return all invoices ordered newest first."""
    return list(db.scalars(select(Invoice).order_by(Invoice.created_at.desc())))


def format_public_check(status_str: str) -> dict[str, Any]:
    """Helper for registry check response."""
    return {"state": status_str}
