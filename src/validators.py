"""File-format and post-extraction quality checks."""

from __future__ import annotations

import io
import logging
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from src.config import ALLOWED_EXTENSIONS
from src.schemas import ExtractedRecord
from src.utils import is_allowed_filename, normalize_extension

logger = logging.getLogger(__name__)

MIN_FILE_BYTES = 8
LOW_CONFIDENCE_THRESHOLD = 5


class DocumentValidationError(ValueError):
    """Raised when an uploaded file cannot be processed."""


def validate_filename(filename: str) -> str:
    """Validate extension and return the normalized suffix."""
    if not filename or not Path(filename).name:
        raise DocumentValidationError("Filename is required.")
    if Path(filename).name != Path(filename).name.replace("\x00", ""):
        raise DocumentValidationError("Invalid filename.")
    if not is_allowed_filename(filename):
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise DocumentValidationError(
            f"Unsupported file type '{normalize_extension(filename) or '(none)'}'. "
            f"Allowed: {allowed}"
        )
    return normalize_extension(filename)


def validate_file_bytes(filename: str, file_bytes: bytes) -> None:
    """Reject empty or obviously corrupted uploads before calling Gemini."""
    validate_filename(filename)
    if not file_bytes or len(file_bytes) < MIN_FILE_BYTES:
        raise DocumentValidationError("The uploaded file is empty or too small to extract.")

    extension = normalize_extension(filename)
    if extension in {".jpg", ".jpeg", ".png"}:
        _validate_image(file_bytes)
    elif extension == ".pdf":
        _validate_pdf(file_bytes)
    elif extension in {".txt", ".eml"}:
        if not file_bytes.strip():
            raise DocumentValidationError("The email/text document contains no content.")


def _validate_image(file_bytes: bytes) -> None:
    try:
        with Image.open(io.BytesIO(file_bytes)) as image:
            image.verify()
    except UnidentifiedImageError as exc:
        raise DocumentValidationError("The image file is corrupted or not a valid JPEG/PNG.") from exc
    except OSError as exc:
        raise DocumentValidationError(f"Unable to read image: {exc}") from exc


def _validate_pdf(file_bytes: bytes) -> None:
    if not file_bytes.lstrip().startswith(b"%PDF"):
        raise DocumentValidationError("The PDF file is missing a valid PDF header.")
    if b"%%EOF" not in file_bytes[-1024:]:
        logger.warning("PDF trailer (%%EOF) was not found near the end of the file.")


def should_flag_for_review(record: ExtractedRecord) -> bool:
    """Return True when extracted data is incomplete or low-confidence."""
    if record.needs_human_review:
        return True
    if record.confidence_score < LOW_CONFIDENCE_THRESHOLD:
        return True
    if record.vendor_or_sender.lower() in {"unknown", "n/a", "none"}:
        return True
    if record.document_type in {"Invoice_PDF", "Receipt_Image"}:
        if record.total_amount <= 0 or record.transaction_date is None:
            return True
    return False
