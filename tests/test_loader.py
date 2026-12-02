"""SQLite loader and CSV export tests."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src import loader
from src.schemas import ExtractedRecord


def test_database_initialization(isolated_storage: Path) -> None:
    loader.initialize_database()
    assert (isolated_storage / "processed" / "etl.db").exists()
    rows = loader.fetch_all_records()
    assert rows == []


def test_record_insertion(isolated_storage: Path, sample_record: ExtractedRecord) -> None:
    row_id = loader.insert_record(
        sample_record,
        file_hash="abc123",
        source_filename="invoice.pdf",
    )
    assert row_id == 1
    rows = loader.fetch_all_records()
    assert len(rows) == 1
    assert rows[0]["vendor_or_sender"] == "Horizon Labs"
    assert rows[0]["file_hash"] == "abc123"


def test_duplicate_detection(isolated_storage: Path, sample_record: ExtractedRecord) -> None:
    loader.insert_record(sample_record, file_hash="dup-hash", source_filename="a.pdf")
    assert loader.hash_exists("dup-hash") is True
    assert loader.hash_exists("other") is False
    with pytest.raises(Exception):
        loader.insert_record(sample_record, file_hash="dup-hash", source_filename="b.pdf")


def test_csv_export_matches_sqlite(isolated_storage: Path, sample_record: ExtractedRecord) -> None:
    loader.insert_record(sample_record, file_hash="hash-1", source_filename="a.pdf")
    csv_path = isolated_storage / "processed" / "clean_records.csv"
    assert csv_path.exists()
    frame = pd.read_csv(csv_path)
    assert len(frame) == 1
    assert frame.iloc[0]["vendor_or_sender"] == "Horizon Labs"


def test_database_reset(isolated_storage: Path, sample_record: ExtractedRecord) -> None:
    loader.insert_record(sample_record, file_hash="hash-1", source_filename="a.pdf")
    loader.reset_database()
    assert loader.fetch_all_records() == []
    frame = pd.read_csv(isolated_storage / "processed" / "clean_records.csv")
    assert frame.empty


def test_review_query(isolated_storage: Path, sample_record: ExtractedRecord) -> None:
    clean = sample_record
    flagged = sample_record.model_copy(update={"needs_human_review": True, "confidence_score": 3})
    loader.insert_record(clean, file_hash="h1", source_filename="clean.pdf")
    loader.insert_record(flagged, file_hash="h2", source_filename="flagged.pdf")
    review = loader.fetch_review_records()
    assert len(review) == 1
    assert review[0]["source_filename"] == "flagged.pdf"
