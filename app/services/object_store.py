"""Encrypted object store abstraction: Local filesystem (default) and optional MinIO/S3."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.core.config import Settings, get_settings


class ObjectStore(ABC):
    """Interface for storing and retrieving encrypted off-chain document blobs."""

    backend_name: str = "base"

    @abstractmethod
    def put_bytes(self, key: str, data: bytes) -> str:
        """Persist encrypted bytes and return an opaque storage URI/path."""

    @abstractmethod
    def get_bytes(self, location: str) -> bytes:
        """Load encrypted bytes from the storage location."""


class LocalObjectStore(ObjectStore):
    """Offline default encrypted blob storage on local disk."""

    backend_name = "local"

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, key: str, data: bytes) -> str:
        target = self.base_dir / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return str(target)

    def get_bytes(self, location: str) -> bytes:
        path = Path(location)
        if not path.exists():
            raise FileNotFoundError(location)
        return path.read_bytes()


class S3ObjectStore(ObjectStore):
    """Optional MinIO / S3-compatible object store adapter."""

    backend_name = "s3"

    def __init__(self, settings: Settings) -> None:
        import boto3  # type: ignore[import-not-found]

        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url or None,
            aws_access_key_id=settings.s3_access_key or None,
            aws_secret_access_key=settings.s3_secret_key or None,
        )

    def put_bytes(self, key: str, data: bytes) -> str:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return f"s3://{self.bucket}/{key}"

    def get_bytes(self, location: str) -> bytes:
        prefix = f"s3://{self.bucket}/"
        key = location[len(prefix) :] if location.startswith(prefix) else location
        obj = self.client.get_object(Bucket=self.bucket, Key=key)
        return bytes(obj["Body"].read())


def get_object_store(settings: Settings | None = None) -> ObjectStore:
    """Return configured ObjectStore, falling back safely to LocalObjectStore."""
    cfg = settings or get_settings()
    if cfg.object_store_backend == "s3" and cfg.s3_endpoint_url:
        try:
            return S3ObjectStore(cfg)
        except Exception:
            pass
    return LocalObjectStore(cfg.storage_dir)
