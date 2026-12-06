import base64
import hashlib
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_MAGIC = b"ISD1"
_NONCE_BYTES = 12


class StorageConfigurationError(ValueError):
    pass


class StorageIntegrityError(ValueError):
    pass


@dataclass(frozen=True)
class EncryptedDocument:
    relative_path: str
    sha256: str
    byte_size: int
    wrapped_key: str
    wrap_nonce: str


class LocalEncryptedStorage:
    def __init__(self, root: Path, wrapping_key_base64: str | None):
        if not wrapping_key_base64:
            raise StorageConfigurationError(
                "Document encryption key is not configured. Run 'make setup' to create a local key."
            )
        try:
            wrapping_key = base64.b64decode(wrapping_key_base64, validate=True)
        except ValueError as exc:
            raise StorageConfigurationError("The local wrapping key is not valid base64.") from exc
        if len(wrapping_key) != 32:
            raise StorageConfigurationError(
                "The local wrapping key must decode to exactly 32 bytes."
            )
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._wrapping_key = wrapping_key

    def encrypt_and_store(self, document_id: str, data: bytes) -> EncryptedDocument:
        data_key = AESGCM.generate_key(bit_length=256)
        data_nonce = secrets.token_bytes(_NONCE_BYTES)
        encrypted = AESGCM(data_key).encrypt(data_nonce, data, document_id.encode("ascii"))
        wrap_nonce = secrets.token_bytes(_NONCE_BYTES)
        aad = f"InvoiceShield document key:{document_id}".encode("ascii")
        wrapped_key = AESGCM(self._wrapping_key).encrypt(wrap_nonce, data_key, aad)
        relative_path = f"{document_id}.enc"
        destination = self.root / relative_path
        file_data = _MAGIC + data_nonce + encrypted
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as encrypted_file:
            encrypted_file.write(file_data)
        return EncryptedDocument(
            relative_path=relative_path,
            sha256=hashlib.sha256(data).hexdigest(),
            byte_size=len(data),
            wrapped_key=base64.b64encode(wrapped_key).decode("ascii"),
            wrap_nonce=base64.b64encode(wrap_nonce).decode("ascii"),
        )

    def decrypt(
        self, document_id: str, relative_path: str, wrapped_key: str, wrap_nonce: str
    ) -> bytes:
        candidate = (self.root / relative_path).resolve()
        if candidate.parent != self.root.resolve():
            raise StorageIntegrityError(
                "Encrypted document path is outside the local storage directory."
            )
        try:
            file_data = candidate.read_bytes()
            wrapped = base64.b64decode(wrapped_key, validate=True)
            key_nonce = base64.b64decode(wrap_nonce, validate=True)
            if file_data[:4] != _MAGIC or len(key_nonce) != _NONCE_BYTES:
                raise StorageIntegrityError("Encrypted document envelope is malformed.")
            aad = f"InvoiceShield document key:{document_id}".encode("ascii")
            data_key = AESGCM(self._wrapping_key).decrypt(key_nonce, wrapped, aad)
            return AESGCM(data_key).decrypt(
                file_data[4 : 4 + _NONCE_BYTES],
                file_data[4 + _NONCE_BYTES :],
                document_id.encode("ascii"),
            )
        except (OSError, ValueError, InvalidTag) as exc:
            if isinstance(exc, StorageIntegrityError):
                raise
            raise StorageIntegrityError(
                "Encrypted document could not be authenticated or read."
            ) from exc

    def remove(self, relative_path: str) -> None:
        candidate = (self.root / relative_path).resolve()
        if candidate.parent == self.root.resolve() and candidate.exists():
            candidate.unlink()
