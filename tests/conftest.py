"""Shared pytest fixtures. Tests never call the live Gemini API."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.schemas import ExtractedRecord


@pytest.fixture
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point SQLite, CSV, and error logs at a temporary directory."""
    processed = tmp_path / "processed"
    failed = tmp_path / "failed"
    processed.mkdir()
    failed.mkdir()
    db_path = processed / "etl.db"
    csv_path = processed / "clean_records.csv"
    error_log = failed / "error_log.txt"

    monkeypatch.setattr("src.loader.DB_PATH", db_path)
    monkeypatch.setattr("src.loader.CSV_PATH", csv_path)
    monkeypatch.setattr("src.loader.ERROR_LOG_PATH", error_log)
    monkeypatch.setattr("src.loader.PROCESSED_DIR", processed)
    monkeypatch.setattr("src.loader.FAILED_DIR", failed)
    return tmp_path


@pytest.fixture
def sample_record() -> ExtractedRecord:
    return ExtractedRecord(
        document_type="Invoice_PDF",
        vendor_or_sender="Horizon Labs",
        transaction_date="2025-10-28",
        total_amount=2499.0,
        currency="INR",
        category="Software",
        summary="Annual NovaDesk Pro software subscription invoice from Horizon Labs.",
        confidence_score=9,
        needs_human_review=False,
    )
