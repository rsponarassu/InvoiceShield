from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "InvoiceShield"
    environment: str = "development"
    database_url: str = "sqlite:///./invoiceshield.db"
    storage_dir: Path = Path("storage/encrypted")
    wrapping_key_base64: str | None = Field(
        default=None, validation_alias="INVOICESHIELD_WRAPPING_KEY_BASE64"
    )
    fingerprint_pepper: str | None = Field(
        default=None, validation_alias="INVOICESHIELD_FINGERPRINT_PEPPER"
    )
    confirmation_signing_secret: str | None = Field(
        default=None, validation_alias="INVOICESHIELD_CONFIRMATION_SIGNING_SECRET"
    )
    ledger_backend: str = Field(default="auto", validation_alias="INVOICESHIELD_LEDGER_BACKEND")
    hardhat_rpc_url: str = Field(
        default="http://127.0.0.1:8545", validation_alias="INVOICESHIELD_HARDHAT_RPC_URL"
    )
    hardhat_lien_registry_address: str | None = Field(
        default=None, validation_alias="INVOICESHIELD_LIEN_REGISTRY_ADDRESS"
    )
    hardhat_audit_anchor_address: str | None = Field(
        default=None, validation_alias="INVOICESHIELD_AUDIT_ANCHOR_ADDRESS"
    )
    audit_batch_interval_seconds: int = Field(
        default=300, ge=1, validation_alias="INVOICESHIELD_AUDIT_BATCH_INTERVAL_SECONDS"
    )
    cors_origins: str = Field(default="*", validation_alias="INVOICESHIELD_CORS_ORIGINS")
    frontend_dist_dir: Path | None = Field(
        default=None, validation_alias="INVOICESHIELD_FRONTEND_DIST"
    )
    max_upload_bytes: int = 10 * 1024 * 1024
    match_tolerance: Decimal = Field(
        default=Decimal("0.01"), ge=0, validation_alias="INVOICESHIELD_MATCH_TOLERANCE"
    )
    risk_auto_offer_threshold: int = Field(
        default=75, ge=1, le=100, validation_alias="INVOICESHIELD_RISK_AUTO_OFFER_THRESHOLD"
    )
    risk_review_threshold: int = Field(
        default=50, ge=0, le=99, validation_alias="INVOICESHIELD_RISK_REVIEW_THRESHOLD"
    )

    @model_validator(mode="after")
    def validate_risk_thresholds(self) -> "Settings":
        if self.risk_review_threshold >= self.risk_auto_offer_threshold:
            raise ValueError("The review score threshold must be below the auto-offer threshold.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
