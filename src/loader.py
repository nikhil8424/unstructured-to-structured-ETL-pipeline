"""SQLite persistence, CSV export, and failed-document logging."""

from __future__ import annotations

import csv
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import pandas as pd

from src.config import CSV_PATH, DB_PATH, ERROR_LOG_PATH, FAILED_DIR, PROCESSED_DIR, ensure_directories
from src.schemas import ExtractedRecord

logger = logging.getLogger(__name__)

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_hash TEXT NOT NULL UNIQUE,
    source_filename TEXT NOT NULL,
    document_type TEXT NOT NULL,
    vendor_or_sender TEXT NOT NULL,
    transaction_date TEXT,
    total_amount REAL NOT NULL,
    currency TEXT NOT NULL,
    category TEXT NOT NULL,
    summary TEXT NOT NULL,
    confidence_score INTEGER NOT NULL,
    needs_human_review INTEGER NOT NULL,
    processed_at TEXT NOT NULL
);
"""


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a transactional SQLite connection with row access by name."""
    ensure_directories()
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(db_path: Path | None = None) -> None:
    """Create the records table if it does not exist."""
    with get_connection(db_path) as connection:
        connection.execute(CREATE_TABLE_SQL)
    logger.info("Database initialized at %s", db_path or DB_PATH)


def hash_exists(file_hash: str, db_path: Path | None = None) -> bool:
    """Return True if this SHA-256 hash was already loaded."""
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        row = connection.execute(
            "SELECT 1 FROM records WHERE file_hash = ? LIMIT 1",
            (file_hash,),
        ).fetchone()
    return row is not None


def insert_record(
    record: ExtractedRecord,
    file_hash: str,
    source_filename: str,
    db_path: Path | None = None,
    csv_path: Path | None = None,
) -> int:
    """Insert a validated record and regenerate the CSV from SQLite.

    Returns:
        The new row id.

    Raises:
        sqlite3.IntegrityError: If file_hash already exists.
    """
    initialize_database(db_path)
    processed_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO records (
                file_hash, source_filename, document_type, vendor_or_sender,
                transaction_date, total_amount, currency, category, summary,
                confidence_score, needs_human_review, processed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_hash,
                source_filename,
                record.document_type,
                record.vendor_or_sender,
                record.transaction_date,
                record.total_amount,
                record.currency,
                record.category,
                record.summary,
                record.confidence_score,
                int(record.needs_human_review),
                processed_at,
            ),
        )
        row_id = int(cursor.lastrowid)
    export_csv(db_path=db_path, csv_path=csv_path)
    return row_id


def fetch_all_records(db_path: Path | None = None) -> list[dict[str, object]]:
    """Return every stored record as dictionaries."""
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM records ORDER BY processed_at DESC, id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def fetch_review_records(db_path: Path | None = None) -> list[dict[str, object]]:
    """Return records flagged for human review."""
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        rows = connection.execute(
            """
            SELECT * FROM records
            WHERE needs_human_review = 1
            ORDER BY confidence_score ASC, processed_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def records_to_dataframe(db_path: Path | None = None) -> pd.DataFrame:
    """Load SQLite records into a pandas DataFrame."""
    records = fetch_all_records(db_path)
    if not records:
        return pd.DataFrame(
            columns=[
                "id",
                "file_hash",
                "source_filename",
                "document_type",
                "vendor_or_sender",
                "transaction_date",
                "total_amount",
                "currency",
                "category",
                "summary",
                "confidence_score",
                "needs_human_review",
                "processed_at",
            ]
        )
    frame = pd.DataFrame(records)
    frame["needs_human_review"] = frame["needs_human_review"].astype(bool)
    return frame


def export_csv(db_path: Path | None = None, csv_path: Path | None = None) -> Path:
    """Regenerate clean_records.csv from SQLite (source of truth)."""
    ensure_directories()
    destination = csv_path or CSV_PATH
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame = records_to_dataframe(db_path)
    frame.to_csv(destination, index=False, quoting=csv.QUOTE_MINIMAL)
    return destination


def reset_database(db_path: Path | None = None, csv_path: Path | None = None) -> None:
    """Delete all records and rewrite an empty CSV."""
    initialize_database(db_path)
    with get_connection(db_path) as connection:
        connection.execute("DELETE FROM records")
        connection.execute("DELETE FROM sqlite_sequence WHERE name = 'records'")
    export_csv(db_path=db_path, csv_path=csv_path)
    logger.info("Database reset complete.")


def log_failed_document(
    filename: str,
    error: Exception | str,
    traceback_text: str | None = None,
    error_log_path: Path | None = None,
) -> None:
    """Append a failed-file entry without writing secrets."""
    FAILED_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    path = error_log_path or ERROR_LOG_PATH
    timestamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    message = str(error)
    lowered = message.lower()
    if "key=" in lowered or "api_key" in lowered:
        message = "Processing failed (sensitive details omitted)."
    block = [
        "=" * 80,
        f"timestamp: {timestamp}",
        f"filename: {filename}",
        f"error: {message}",
    ]
    if traceback_text:
        block.append("traceback:")
        block.append(traceback_text)
    block.append("")
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(block) + "\n")
    logger.error("Failed document logged: %s", filename)
