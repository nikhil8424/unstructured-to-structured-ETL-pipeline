"""ETL orchestrator: ingest, extract, validate, load, and report."""

from __future__ import annotations

import logging
import traceback
from dataclasses import dataclass
from typing import Callable, Iterable

from src import loader
from src.extractor import ExtractionError, PermanentExtractionError, extract_document
from src.schemas import (
    ExtractedRecord,
    FileProcessingResult,
    PipelineRunResult,
    ProcessingStatus,
)
from src.utils import document_type_for, mime_type_for, sha256_bytes
from src.validators import (
    DocumentValidationError,
    should_flag_for_review,
    validate_file_bytes,
)

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int, str], None]


@dataclass
class UploadedDocument:
    """In-memory representation of an uploaded file."""

    filename: str
    content: bytes


def process_documents(
    files: Iterable[UploadedDocument],
    api_key: str,
    progress_callback: ProgressCallback | None = None,
    extract_fn: Callable[..., ExtractedRecord] = extract_document,
) -> PipelineRunResult:
    """Process many uploads independently and return aggregate statistics.

    A single failed file never stops the remainder of the batch.
    """
    documents = list(files)
    results: list[FileProcessingResult] = []
    total = len(documents)

    for index, document in enumerate(documents, start=1):
        if progress_callback:
            progress_callback(index, total, document.filename)
        result = process_single_document(document, api_key, extract_fn=extract_fn)
        results.append(result)

    return PipelineRunResult(
        results=results,
        processed_count=sum(1 for item in results if item.status == ProcessingStatus.PROCESSED),
        skipped_count=sum(
            1 for item in results if item.status == ProcessingStatus.SKIPPED_DUPLICATE
        ),
        failed_count=sum(1 for item in results if item.status == ProcessingStatus.FAILED),
        review_count=sum(
            1 for item in results if item.status == ProcessingStatus.NEEDS_HUMAN_REVIEW
        ),
    )


def process_single_document(
    document: UploadedDocument,
    api_key: str,
    extract_fn: Callable[..., ExtractedRecord] = extract_document,
) -> FileProcessingResult:
    """Run the full ETL path for one file."""
    filename = document.filename
    try:
        validate_file_bytes(filename, document.content)
        file_hash = sha256_bytes(document.content)

        if loader.hash_exists(file_hash):
            logger.info("Skipping duplicate file %s (%s)", filename, file_hash[:12])
            return FileProcessingResult(
                filename=filename,
                status=ProcessingStatus.SKIPPED_DUPLICATE,
                file_hash=file_hash,
                error="This file was already processed (identical SHA-256 hash).",
            )

        mime_type = mime_type_for(filename)
        record = extract_fn(
            file_bytes=document.content,
            filename=filename,
            mime_type=mime_type,
            api_key=api_key,
        )

        if should_flag_for_review(record) and not record.needs_human_review:
            record = record.model_copy(update={"needs_human_review": True})

        expected_type = document_type_for(filename)
        if record.document_type != expected_type:
            record = record.model_copy(update={"document_type": expected_type})

        loader.insert_record(record, file_hash=file_hash, source_filename=filename)

        status = (
            ProcessingStatus.NEEDS_HUMAN_REVIEW
            if record.needs_human_review
            else ProcessingStatus.PROCESSED
        )
        return FileProcessingResult(
            filename=filename,
            status=status,
            file_hash=file_hash,
            record=record,
        )
    except (DocumentValidationError, PermanentExtractionError, ExtractionError) as exc:
        return _fail(filename, exc)
    except Exception as exc:  # noqa: BLE001 - isolate unexpected per-file failures
        return _fail(filename, exc)


def _fail(filename: str, exc: Exception) -> FileProcessingResult:
    trace = traceback.format_exc()
    loader.log_failed_document(filename, exc, traceback_text=trace)
    logger.exception("Document failed: %s", filename)
    return FileProcessingResult(
        filename=filename,
        status=ProcessingStatus.FAILED,
        error=str(exc),
    )
