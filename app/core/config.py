"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings with safe offline defaults for demo/prototype usage."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "InvoiceShield"
    app_version: str = "0.1.0"
    demo_mode: bool = True

    database_url: str = "sqlite:///./invoiceshield.db"
    storage_dir: Path = Path("./storage")
    model_path: Path = Path("./storage/anomaly_model.joblib")
    xgb_model_path: Path = Path("./storage/xgb_risk_model.joblib")
    object_store_backend: Literal["local", "s3"] = "local"
    s3_endpoint_url: str = ""
    s3_bucket: str = "invoiceshield"
    s3_access_key: str = ""
    s3_secret_key: str = ""

    # Security keys (dev-only defaults; override in .env outside local demo)
    jwt_secret: str = "dev-only-jwt-secret-change-me-32chars"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120
    master_key: str = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    fingerprint_pepper: str = "dev-only-fingerprint-pepper-change-me"
    confirmation_secret: str = "dev-only-confirmation-secret-change-me"

    # AI, OCR, and verification parameters
    ocr_provider: Literal["none", "paddleocr"] = "none"
    llm_provider: Literal["none", "gemini", "openai", "anthropic", "ollama"] = "none"
    llm_api_key: str = ""
    llm_model: str = ""
    ollama_base_url: str = "http://localhost:11434"
    verification_tolerance_pct: float = Field(default=0.01, ge=0.0, le=0.25)
    rate_limit_per_minute: int = Field(default=300, ge=0)

    # Ledger backend
    ledger_backend: Literal["local", "evm"] = "local"
    evm_rpc_url: str = "http://127.0.0.1:8545"
    evm_private_key: str = ""
    evm_lien_registry_address: str = ""
    evm_audit_anchor_address: str = ""


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
