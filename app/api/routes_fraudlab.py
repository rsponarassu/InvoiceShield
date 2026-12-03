"""Fraud Lab evaluation endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import AuthenticatedUser, require_roles
from app.schemas.auth import UserRole
from app.schemas.common import ErrorEnvelope
from app.services.fraudlab import get_fraud_lab_run, get_latest_fraud_lab_run, run_fraud_lab

router = APIRouter(prefix="/fraudlab", tags=["fraudlab"])


@router.post(
    "/run",
    summary="Run synthetic clean + attack scenarios through the InvoiceShield pipeline",
    responses={401: {"model": ErrorEnvelope, "description": "Unauthorized"}},
)
def trigger_fraud_lab(
    _user: AuthenticatedUser = Depends(
        require_roles(UserRole.AUDITOR, UserRole.LENDER, UserRole.SUPPLIER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute synthetic Fraud Lab run and return precision, recall, and per-attack metrics."""
    run = run_fraud_lab(db)
    return {
        "run_id": run.id,
        "status": run.status,
        "simulated": run.simulated,
        "summary": run.summary,
        "cases": run.cases,
        "created_at": run.created_at,
    }


@router.get(
    "/latest",
    summary="Fetch the most recent Fraud Lab run if present",
)
def read_latest_fraud_lab(
    _user: AuthenticatedUser = Depends(
        require_roles(UserRole.AUDITOR, UserRole.LENDER, UserRole.SUPPLIER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return latest completed Fraud Lab run or null if none executed yet."""
    run = get_latest_fraud_lab_run(db)
    if run is None:
        return {"run": None}
    return {
        "run": {
            "run_id": run.id,
            "status": run.status,
            "simulated": run.simulated,
            "summary": run.summary,
            "cases": run.cases,
            "created_at": run.created_at,
        }
    }


@router.get(
    "/results/{run_id}",
    summary="Fetch results of a prior Fraud Lab run",
    responses={404: {"model": ErrorEnvelope, "description": "Run ID not found"}},
)
def read_fraud_lab_results(
    run_id: str,
    _user: AuthenticatedUser = Depends(
        require_roles(UserRole.AUDITOR, UserRole.LENDER, UserRole.SUPPLIER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return summary and per-case details for a completed Fraud Lab run."""
    run = get_fraud_lab_run(db, run_id)
    if run is None:
        raise AppError(
            code="FRAUDLAB_RUN_NOT_FOUND",
            message=f"FraudLab run '{run_id}' not found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return {
        "run_id": run.id,
        "status": run.status,
        "simulated": run.simulated,
        "summary": run.summary,
        "cases": run.cases,
        "created_at": run.created_at,
    }
