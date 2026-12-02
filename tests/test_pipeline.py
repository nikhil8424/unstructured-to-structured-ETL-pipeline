"""ETL orchestrator tests with a mocked extractor."""

from __future__ import annotations

from pathlib import Path

from src.pipeline import UploadedDocument, process_documents
from src.schemas import ExtractedRecord, ProcessingStatus


def _record(**overrides: object) -> ExtractedRecord:
    payload: dict[str, object] = {
        "document_type": "Email",
        "vendor_or_sender": "Northwind Support",
        "transaction_date": "2025-11-03",
        "total_amount": 2499.0,
        "currency": "INR",
        "category": "Refund",
        "summary": "Refund confirmation for a duplicate software charge.",
        "confidence_score": 9,
        "needs_human_review": False,
    }
    payload.update(overrides)
    return ExtractedRecord.model_validate(payload)


def test_valid_document_processing(isolated_storage: Path) -> None:
    def fake_extract(**kwargs: object) -> ExtractedRecord:
        return _record()

    run = process_documents(
        [UploadedDocument(filename="note.txt", content=b"Refund processed for order 1")],
        api_key="test-key",
        extract_fn=fake_extract,
    )
    assert run.processed_count == 1
    assert run.failed_count == 0
    assert run.results[0].status == ProcessingStatus.PROCESSED
    assert run.results[0].record is not None


def test_duplicate_document_skipping(isolated_storage: Path) -> None:
    calls = {"count": 0}

    def fake_extract(**kwargs: object) -> ExtractedRecord:
        calls["count"] += 1
        return _record()

    docs = [
        UploadedDocument(filename="note.txt", content=b"Same payload for hashing 12345678"),
        UploadedDocument(filename="copy.txt", content=b"Same payload for hashing 12345678"),
    ]
    run = process_documents(docs, api_key="test-key", extract_fn=fake_extract)
    assert calls["count"] == 1
    assert run.processed_count == 1
    assert run.skipped_count == 1
    assert run.results[1].status == ProcessingStatus.SKIPPED_DUPLICATE


def test_failed_document_handling(isolated_storage: Path) -> None:
    def fake_extract(**kwargs: object) -> ExtractedRecord:
        raise RuntimeError("simulated Gemini outage")

    run = process_documents(
        [UploadedDocument(filename="note.txt", content=b"This will fail during extract")],
        api_key="test-key",
        extract_fn=fake_extract,
    )
    assert run.failed_count == 1
    assert run.results[0].status == ProcessingStatus.FAILED
    log = (isolated_storage / "failed" / "error_log.txt").read_text(encoding="utf-8")
    assert "note.txt" in log


def test_independent_processing_of_multiple_files(isolated_storage: Path) -> None:
    def fake_extract(filename: str, **kwargs: object) -> ExtractedRecord:
        if filename == "bad.txt":
            raise RuntimeError("boom")
        return _record(vendor_or_sender=str(filename))

    docs = [
        UploadedDocument(filename="good1.txt", content=b"first successful document body"),
        UploadedDocument(filename="bad.txt", content=b"second document that should fail"),
        UploadedDocument(filename="good2.txt", content=b"third successful document body"),
    ]
    run = process_documents(docs, api_key="test-key", extract_fn=fake_extract)
    assert run.processed_count == 2
    assert run.failed_count == 1
    statuses = [item.status for item in run.results]
    assert statuses == [
        ProcessingStatus.PROCESSED,
        ProcessingStatus.FAILED,
        ProcessingStatus.PROCESSED,
    ]


def test_needs_human_review_status(isolated_storage: Path) -> None:
    def fake_extract(**kwargs: object) -> ExtractedRecord:
        return _record(needs_human_review=True, confidence_score=4)

    run = process_documents(
        [UploadedDocument(filename="blurry.txt", content=b"ambiguous support email body")],
        api_key="test-key",
        extract_fn=fake_extract,
    )
    assert run.review_count == 1
    assert run.processed_count == 0
    assert run.results[0].status == ProcessingStatus.NEEDS_HUMAN_REVIEW


def test_invalid_extension_fails_without_extractor(isolated_storage: Path) -> None:
    def fake_extract(**kwargs: object) -> ExtractedRecord:
        raise AssertionError("extractor should not be called")

    run = process_documents(
        [UploadedDocument(filename="notes.docx", content=b"not supported")],
        api_key="test-key",
        extract_fn=fake_extract,
    )
    assert run.failed_count == 1
    assert "Unsupported" in (run.results[0].error or "")
