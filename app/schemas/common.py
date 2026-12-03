"""Shared response schemas and error envelope models."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    """Structured error body inside the standard envelope."""

    code: str
    message: str
    details: Any = None


class ErrorEnvelope(BaseModel):
    """Standard API error envelope: {error: {code, message, details}}."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "error": {
                    "code": "ALREADY_FINANCED",
                    "message": "An active lien already exists for this invoice commitment.",
                    "details": {"state": "FINANCED"},
                }
            }
        }
    )

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Service liveness and database connectivity status."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "ok",
                "app": "InvoiceShield",
                "version": "0.1.0",
                "database": "ok",
                "demo_mode": True,
            }
        }
    )

    status: str
    app: str
    version: str
    database: str
    demo_mode: bool


class PublicConfigResponse(BaseModel):
    """Non-sensitive active provider and backend configuration."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "app": "InvoiceShield",
                "version": "0.1.0",
                "demo_mode": True,
                "llm_provider": "none",
                "llm_fallback_active": True,
                "ocr_provider": "none",
                "object_store_backend": "local",
                "ledger_backend": "local",
                "ml_models": ["IsolationForest", "XGBoost+SHAP (advisory)"],
                "verification_tolerance_pct": 0.01,
                "simulated_components": [
                    "gstin_irn_lookup",
                    "buyer_payment_history",
                    "erp_three_way_match_docs",
                    "fraudlab_synthetic_sets",
                ],
            }
        }
    )

    app: str
    version: str
    demo_mode: bool
    llm_provider: str
    llm_fallback_active: bool
    ocr_provider: str = "none"
    object_store_backend: str = "local"
    ledger_backend: str
    ml_models: list[str] = Field(default_factory=list)
    verification_tolerance_pct: float
    simulated_components: list[str] = Field(default_factory=list)
