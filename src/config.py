"""Centralized configuration for the GenAI ETL pipeline."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

DATA_DIR: Path = PROJECT_ROOT / "data"
RAW_DIR: Path = DATA_DIR / "raw"
PROCESSED_DIR: Path = DATA_DIR / "processed"
FAILED_DIR: Path = DATA_DIR / "failed"

DB_PATH: Path = PROCESSED_DIR / "etl.db"
CSV_PATH: Path = PROCESSED_DIR / "clean_records.csv"
ERROR_LOG_PATH: Path = FAILED_DIR / "error_log.txt"

GEMINI_MODEL: str = "gemini-3.5-flash-lite"
GEMINI_TEMPERATURE: float = 0.1
GEMINI_TIMEOUT_MS: int = 120_000
MAX_RETRIES: int = 3
RETRY_BASE_SECONDS: float = 1.5

ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {".txt", ".eml", ".pdf", ".jpg", ".jpeg", ".png"}
)

EXTENSION_TO_MIME: dict[str, str] = {
    ".txt": "text/plain",
    ".eml": "message/rfc822",
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}

EXTENSION_TO_DOCUMENT_TYPE: dict[str, str] = {
    ".txt": "Email",
    ".eml": "Email",
    ".pdf": "Invoice_PDF",
    ".jpg": "Receipt_Image",
    ".jpeg": "Receipt_Image",
    ".png": "Receipt_Image",
}

ISO_CURRENCY_PATTERN: str = r"^[A-Z]{3}$"
DATE_PATTERN: str = r"^\d{4}-\d{2}-\d{2}$"

SYSTEM_INSTRUCTION: str = (
    "You are a precise document information extraction engine. "
    "Extract only information explicitly supported by the provided document. "
    "Do not hallucinate, estimate, or invent missing values. "
    "Standardize dates to YYYY-MM-DD. "
    "Return valid structured JSON following the supplied schema. "
    "If the document is blurry, ambiguous, incomplete, or missing important "
    "transaction details, set needs_human_review to true. "
    "If a field is unavailable, use its specified default or null value."
)


def get_api_key(override: str | None = None) -> str | None:
    """Return a Gemini API key from an override or the environment."""
    if override and override.strip():
        return override.strip()
    key = os.getenv("GEMINI_API_KEY", "").strip()
    return key or None


def ensure_directories() -> None:
    """Create runtime data directories if they do not exist."""
    for path in (RAW_DIR, PROCESSED_DIR, FAILED_DIR):
        path.mkdir(parents=True, exist_ok=True)


def configure_logging(level: int = logging.INFO) -> None:
    """Configure application-wide logging once."""
    if logging.getLogger().handlers:
        logging.getLogger().setLevel(level)
        return
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


configure_logging()
ensure_directories()
