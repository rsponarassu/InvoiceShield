from __future__ import annotations

import hmac
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db_session
from app.engines.risk import evaluate_risk, reason_codes_json
from app.models.entities import (
    BuyerConfirmation,
    ConfirmationLink,
    Invoice,
    Offer,
    RiskAssessment,
    VerificationResult,
)
from app.services.audit import append_event
from app.services.confirmation_tokens import (
    issue_confirmation_token,
    nonce_digest,
    verify_confirmation_token,
)

router = APIRouter(tags=["buyer-confirmation"])
DbSession = Annotated[Session, Depends(get_db_session)]


class ConfirmationDecision(BaseModel):
    decision: Literal["accept", "dispute"]


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _settings_secret() -> str:
    secret = get_settings().confirmation_signing_secret
    if not secret or len(secret.encode("utf-8")) < 32:
        raise HTTPException(
            status_code=503,
            detail="Local confirmation signing secret is not configured. Run make setup.",
        )
    return secret


def _token_link(session: Session, signed_token: str) -> tuple[Invoice, ConfirmationLink]:
    settings = get_settings()
    signed = verify_confirmation_token(signed_token, settings.confirmation_signing_secret or "")
    if signed is None:
        raise HTTPException(status_code=404, detail="Confirmation link is invalid or expired.")
    invoice = session.get(Invoice, signed.invoice_id)
    link = session.scalar(
        select(ConfirmationLink).where(ConfirmationLink.invoice_id == signed.invoice_id)
    )
    if (
        invoice is None
        or link is None
        or not hmac.compare_digest(link.nonce_digest, nonce_digest(signed.nonce))
    ):
        raise HTTPException(status_code=404, detail="Confirmation link is invalid or expired.")
    if _as_utc(link.expires_at) <= datetime.now(UTC):
        raise HTTPException(status_code=410, detail="Confirmation link has expired.")
    if link.used_at is not None:
        raise HTTPException(status_code=409, detail="Confirmation link has already been used.")
    if invoice.status != "VERIFIED":
        raise HTTPException(status_code=409, detail="Only verified invoices can be confirmed.")
    return invoice, link


@router.post("/invoices/{invoice_id}/confirmation-link", status_code=201)
def issue_link(invoice_id: str, session: DbSession) -> dict[str, object]:
    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    if invoice.status != "VERIFIED":
        raise HTTPException(
            status_code=409, detail="Only verified invoices can receive a buyer confirmation link."
        )
    secret = _settings_secret()
    token, digest, expires_at = issue_confirmation_token(invoice.id, secret)
    link = session.scalar(select(ConfirmationLink).where(ConfirmationLink.invoice_id == invoice.id))
    if link is None:
        session.add(
            ConfirmationLink(invoice_id=invoice.id, nonce_digest=digest, expires_at=expires_at)
        )
    else:
        link.nonce_digest = digest
        link.expires_at = expires_at
        link.used_at = None
    append_event(
        session, invoice.id, "confirmation.link_issued", {"expires_at": expires_at.isoformat()}
    )
    session.commit()
    return {
        "invoice_id": invoice.id,
        "confirmation_path": f"/confirm/{token}",
        "expires_at": expires_at.isoformat(),
        "source_label": "Local demo link; no email sent",
    }


@router.get("/confirm/{signed_token}")
def read_confirmation(signed_token: str, session: DbSession) -> dict[str, object]:
    invoice, _ = _token_link(session, signed_token)
    return {
        "invoice_id": invoice.id,
        "status": invoice.status,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
        "supplier_name": invoice.supplier_name,
        "buyer_name": invoice.buyer_name,
        "currency": invoice.currency,
        "amount": str(invoice.amount) if invoice.amount is not None else None,
        "decision": None,
        "source_label": "Synthetic invoice data",
    }


@router.post("/confirm/{signed_token}")
def submit_confirmation(
    signed_token: str, request: ConfirmationDecision, session: DbSession
) -> dict[str, object]:
    invoice, link = _token_link(session, signed_token)
    existing = session.scalar(
        select(BuyerConfirmation).where(BuyerConfirmation.invoice_id == invoice.id)
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="A buyer decision has already been recorded.")

    now = datetime.now(UTC)
    claimed = session.execute(
        update(ConfirmationLink)
        .where(
            ConfirmationLink.id == link.id,
            ConfirmationLink.nonce_digest == link.nonce_digest,
            ConfirmationLink.used_at.is_(None),
            ConfirmationLink.expires_at > now,
        )
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        session.rollback()
        raise HTTPException(status_code=409, detail="Confirmation link has already been used.")
    link.used_at = now
    state = "accepted" if request.decision == "accept" else "disputed"
    session.add(BuyerConfirmation(invoice_id=invoice.id, state=state, confirmed_at=now))
    offer_data: dict[str, object] | None = None
    risk_data: dict[str, object] | None = None
    if request.decision == "dispute":
        invoice.status = "DISPUTED"
    else:
        outcomes = session.scalars(
            select(VerificationResult.outcome).where(VerificationResult.invoice_id == invoice.id)
        ).all()
        result = evaluate_risk(
            verification_outcomes=list(outcomes),
            buyer_accepted=True,
            buyer_tax_id=invoice.buyer_tax_id,
            amount=invoice.amount or Decimal("0"),
            auto_offer_threshold=get_settings().risk_auto_offer_threshold,
            review_threshold=get_settings().risk_review_threshold,
        )
        score = result["trust_score"]
        assessment = RiskAssessment(
            invoice_id=invoice.id,
            profile_version=str(result["profile_version"]),
            trust_score=score,
            tier=str(result["tier"]),
            score_status=str(result["score_status"]),
            coverage=Decimal(str(result["coverage"])),
            confidence_score=int(result["confidence_score"]),
            confidence_label=str(result["confidence_label"]),
            dimensions=json.dumps(result["dimensions"], sort_keys=True, separators=(",", ":")),
            reason_codes=reason_codes_json(result),
            probability_of_default=Decimal(str(result["probability_of_default"]))
            if result["probability_of_default"] is not None
            else None,
            loss_given_default=Decimal(str(result["loss_given_default"]))
            if result["loss_given_default"] is not None
            else None,
            expected_loss=Decimal(str(result["expected_loss"]))
            if result["expected_loss"] is not None
            else None,
            source_label="Simulated",
        )
        session.add(assessment)
        if result["tier"] == "REJECT":
            invoice.status = "REJECTED"
        elif result["offer_eligible"]:
            advance_rate = Decimal(str(result["advance_rate"])) * 100
            offer = Offer(
                invoice_id=invoice.id,
                trust_score=int(score),
                tier=str(result["tier"]),
                advance_rate=advance_rate,
                fee=Decimal(str(result["fee"])),
                reason_codes=reason_codes_json(result),
            )
            session.add(offer)
            invoice.status = "OFFERED"
        else:
            invoice.status = "CONFIRMED"
        session.flush()
        risk_data = _risk_out(assessment)
        offer_row = session.scalar(select(Offer).where(Offer.invoice_id == invoice.id))
        offer_data = _offer_out(offer_row, invoice.amount) if offer_row else None

    append_event(
        session,
        invoice.id,
        "buyer.decision_recorded",
        {"decision": state, "status": invoice.status},
    )
    session.commit()
    return {
        "invoice_id": invoice.id,
        "status": invoice.status,
        "decision": state,
        "risk_assessment": risk_data,
        "offer": offer_data,
    }


def _risk_out(item: RiskAssessment) -> dict[str, object]:
    return {
        "profile_version": item.profile_version,
        "trust_score": item.trust_score,
        "tier": item.tier,
        "score_status": item.score_status,
        "coverage": float(item.coverage),
        "confidence_score": item.confidence_score,
        "confidence_label": item.confidence_label,
        "dimensions": json.loads(item.dimensions),
        "reason_codes": json.loads(item.reason_codes),
        "probability_of_default": str(item.probability_of_default)
        if item.probability_of_default is not None
        else None,
        "loss_given_default": str(item.loss_given_default)
        if item.loss_given_default is not None
        else None,
        "expected_loss": str(item.expected_loss) if item.expected_loss is not None else None,
        "source_label": item.source_label,
    }


def _offer_out(item: Offer | None, invoice_amount: Decimal | None) -> dict[str, object] | None:
    if item is None:
        return None
    return {
        "trust_score": item.trust_score,
        "tier": item.tier,
        "advance_rate": str(item.advance_rate),
        "advance_amount": str(
            (invoice_amount or Decimal("0")) * item.advance_rate / Decimal("100")
        ),
        "fee": str(item.fee),
        "reason_codes": json.loads(item.reason_codes),
        "source_label": "Simulated terms",
    }
