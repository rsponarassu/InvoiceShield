"""Cryptographic utilities: AES-256-GCM envelope encryption, SHA-256, and perceptual dhash."""

import base64
import hashlib
import io
import os
from dataclasses import dataclass

import pymupdf
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image, ImageChops


@dataclass(frozen=True)
class EncryptedBlob:
    """Result of envelope-encrypting a document payload."""

    ciphertext: bytes
    wrapped_dek: str
    nonce: str
    key_nonce: str


def _decode_master_key(master_key_b64: str) -> bytes:
    """Decode a base64-encoded 32-byte master key (or derive 32 bytes via SHA-256 if non-32B)."""
    try:
        raw = base64.urlsafe_b64decode(master_key_b64.encode("ascii"))
    except Exception:
        raw = master_key_b64.encode("utf-8")
    if len(raw) != 32:
        return hashlib.sha256(raw).digest()
    return raw


def encrypt_envelope(plaintext: bytes, master_key_b64: str) -> EncryptedBlob:
    """Encrypt plaintext with a random 256-bit DEK and wrap the DEK with the master key."""
    kek = _decode_master_key(master_key_b64)
    dek = os.urandom(32)
    data_nonce = os.urandom(12)
    key_nonce = os.urandom(12)

    ciphertext = AESGCM(dek).encrypt(data_nonce, plaintext, None)
    wrapped_dek = AESGCM(kek).encrypt(key_nonce, dek, None)

    return EncryptedBlob(
        ciphertext=ciphertext,
        wrapped_dek=base64.b64encode(wrapped_dek).decode("ascii"),
        nonce=base64.b64encode(data_nonce).decode("ascii"),
        key_nonce=base64.b64encode(key_nonce).decode("ascii"),
    )


def decrypt_envelope(
    ciphertext: bytes,
    wrapped_dek_b64: str,
    nonce_b64: str,
    key_nonce_b64: str,
    master_key_b64: str,
) -> bytes:
    """Unwrap DEK with master key and decrypt AES-256-GCM ciphertext."""
    kek = _decode_master_key(master_key_b64)
    wrapped_dek = base64.b64decode(wrapped_dek_b64)
    data_nonce = base64.b64decode(nonce_b64)
    key_nonce = base64.b64decode(key_nonce_b64)

    dek = AESGCM(kek).decrypt(key_nonce, wrapped_dek, None)
    return AESGCM(dek).decrypt(data_nonce, ciphertext, None)


def compute_sha256(data: bytes) -> str:
    """Return lowercase hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_pdf_dhash(pdf_bytes: bytes) -> str | None:
    """Compute a 64-bit difference hash (16 hex chars) of the rendered first PDF page."""
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        if doc.page_count == 0:
            doc.close()
            return None
        page = doc.load_page(0)
        pix = page.get_pixmap(dpi=96, colorspace=pymupdf.csGRAY)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
        doc.close()
    except Exception:
        return None

    # Crop away outer white margins so dhash focuses on document content layout
    bg = Image.new("L", img.size, 255)
    diff = ImageChops.difference(img, bg)
    bbox = diff.getbbox()
    if bbox:
        img = img.crop(bbox)

    resized = img.resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(resized.getdata())
    bits = 0
    for row in range(8):
        row_start = row * 9
        for col in range(8):
            left = pixels[row_start + col]
            right = pixels[row_start + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def dhash_hamming_distance(hash_a: str, hash_b: str) -> int:
    """Return Hamming distance between two 64-bit hex dhash strings."""
    return (int(hash_a, 16) ^ int(hash_b, 16)).bit_count()
