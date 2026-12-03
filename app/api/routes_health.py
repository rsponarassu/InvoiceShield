"""Health and public configuration endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.schemas.common import HealthResponse, PublicConfigResponse

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check service and database health",
    responses={
        200: {
            "description": "Service is healthy",
            "content": {
                "application/json": {
                    "example": {
                        "status": "ok",
                        "app": "InvoiceShield",
                        "version": "0.1.0",
                        "database": "ok",
                        "demo_mode": True,
                    }
                }
            },
        }
    },
)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify API responsiveness and SQLite/Postgres database connectivity."""
    settings = get_settings()
    db.execute(text("SELECT 1"))
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        database="ok",
        demo_mode=settings.demo_mode,
    )


@router.get(
    "/config/public",
    response_model=PublicConfigResponse,
    summary="Inspect active AI and ledger providers",
    responses={
        200: {
            "description": "Public non-secret configuration",
            "content": {
                "application/json": {
                    "example": {
                        "app": "InvoiceShield",
                        "version": "0.1.0",
                        "demo_mode": True,
                        "llm_provider": "none",
                        "llm_fallback_active": True,
                        "ledger_backend": "local",
                        "verification_tolerance_pct": 0.01,
                        "simulated_components": [
                            "gstin_lookup",
                            "buyer_payment_history",
                            "erp_three_way_match_docs",
                            "fraudlab_synthetic_sets",
                        ],
                    }
                }
            },
        }
    },
)
def get_public_config() -> PublicConfigResponse:
    """Expose active non-secret AI provider, ledger backend, and simulated feature flags."""
    settings = get_settings()
    return PublicConfigResponse(
        app=settings.app_name,
        version=settings.app_version,
        demo_mode=settings.demo_mode,
        llm_provider=settings.llm_provider,
        llm_fallback_active=settings.llm_provider == "none",
        ocr_provider=settings.ocr_provider,
        object_store_backend=settings.object_store_backend,
        ledger_backend=settings.ledger_backend,
        ml_models=["IsolationForest", "XGBoost+SHAP (advisory)"],
        verification_tolerance_pct=settings.verification_tolerance_pct,
        simulated_components=[
            "gstin_irn_lookup",
            "buyer_payment_history",
            "erp_three_way_match_docs",
            "fraudlab_synthetic_sets",
        ],
    )
