"""Pydantic schemas for structured document extraction."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.config import DATE_PATTERN, ISO_CURRENCY_PATTERN

DocumentType = Literal["Email", "Invoice_PDF", "Receipt_Image"]
CategoryType = Literal[
    "Travel",
    "Food",
    "Software",
    "Office Supplies",
    "Refund",
    "Other",
]

DOCUMENT_TYPES: tuple[str, ...] = ("Email", "Invoice_PDF", "Receipt_Image")
CATEGORIES: tuple[str, ...] = (
    "Travel",
    "Food",
    "Software",
    "Office Supplies",
    "Refund",
    "Other",
)


class ExtractedRecord(BaseModel):
    """Validated, analysis-ready record extracted from an unstructured document."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    document_type: DocumentType = Field(
        ...,
        description="Source document class inferred from content and file type.",
    )
    vendor_or_sender: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Vendor name or email sender. Use 'Unknown' only if truly absent.",
    )
    transaction_date: Optional[str] = Field(
        default=None,
        description="Transaction or message date in YYYY-MM-DD. Null if missing.",
    )
    total_amount: float = Field(
        default=0.0,
        ge=0.0,
        description="Document total. Use 0.0 when no amount is present.",
    )
    currency: str = Field(
        ...,
        min_length=3,
        max_length=3,
        description="Three-letter ISO 4217 currency code such as INR, USD, or EUR.",
    )
    category: CategoryType = Field(
        ...,
        description="Business spending category for analytics.",
    )
    summary: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="One-sentence factual summary of the document.",
    )
    confidence_score: int = Field(
        ...,
        ge=1,
        le=10,
        description="Model confidence from 1 (very low) to 10 (very high).",
    )
    needs_human_review: bool = Field(
        ...,
        description="True when the document is ambiguous, incomplete, or uncertain.",
    )

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        code = value.strip().upper()
        if not re.fullmatch(ISO_CURRENCY_PATTERN, code):
            raise ValueError("currency must be a three-letter ISO 4217 code")
        return code

    @field_validator("transaction_date", mode="before")
    @classmethod
    def validate_transaction_date(cls, value: object) -> Optional[str]:
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        text = str(value).strip()
        if not text or text.lower() in {"none", "null", "n/a", "na"}:
            return None
        if not re.fullmatch(DATE_PATTERN, text):
            raise ValueError("transaction_date must use YYYY-MM-DD format")
        year, month, day = (int(part) for part in text.split("-"))
        date(year, month, day)  # raises ValueError for impossible calendar dates
        return text

    @field_validator("vendor_or_sender", "summary")
    @classmethod
    def reject_blank_strings(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("field cannot be empty")
        return cleaned


class ProcessingStatus:
    """Pipeline outcome labels for a single uploaded file."""

    PROCESSED = "PROCESSED"
    SKIPPED_DUPLICATE = "SKIPPED_DUPLICATE"
    FAILED = "FAILED"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class FileProcessingResult(BaseModel):
    """Per-file ETL outcome returned to the UI and tests."""

    filename: str
    status: str
    file_hash: str = ""
    record: Optional[ExtractedRecord] = None
    error: Optional[str] = None


class PipelineRunResult(BaseModel):
    """Aggregated statistics for one ETL batch."""

    results: list[FileProcessingResult]
    processed_count: int = 0
    skipped_count: int = 0
    failed_count: int = 0
    review_count: int = 0
