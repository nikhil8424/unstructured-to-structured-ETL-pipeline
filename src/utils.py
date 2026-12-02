"""Shared helpers for hashing, sanitization, and file metadata."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from src.config import ALLOWED_EXTENSIONS, EXTENSION_TO_DOCUMENT_TYPE, EXTENSION_TO_MIME

logger = logging.getLogger(__name__)


def sha256_bytes(content: bytes) -> str:
    """Return a hex SHA-256 digest of raw file bytes."""
    return hashlib.sha256(content).hexdigest()


def normalize_extension(filename: str) -> str:
    """Return a lowercase file extension including the leading dot."""
    return Path(filename).suffix.lower()


def is_allowed_filename(filename: str) -> bool:
    """Return True when the filename uses a supported extension."""
    return normalize_extension(filename) in ALLOWED_EXTENSIONS


def mime_type_for(filename: str) -> str:
    """Map a filename to its MIME type."""
    extension = normalize_extension(filename)
    try:
        return EXTENSION_TO_MIME[extension]
    except KeyError as exc:
        raise ValueError(f"Unsupported file extension: {extension or '(none)'}") from exc


def document_type_for(filename: str) -> str:
    """Map a filename to the ExtractedRecord document_type value."""
    extension = normalize_extension(filename)
    try:
        return EXTENSION_TO_DOCUMENT_TYPE[extension]
    except KeyError as exc:
        raise ValueError(f"Unsupported file extension: {extension or '(none)'}") from exc


def mask_secret(value: str | None) -> str:
    """Return a log-safe representation of an API key."""
    if not value:
        return "(missing)"
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}…{value[-2:]}"


def decode_text(file_bytes: bytes) -> str:
    """Decode email/text bytes without raising on mixed encodings."""
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            text = file_bytes.decode(encoding)
            if text.strip():
                return text
        except UnicodeDecodeError:
            continue
    return file_bytes.decode("utf-8", errors="replace")
