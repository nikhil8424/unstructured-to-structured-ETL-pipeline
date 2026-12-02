"""Pydantic schema validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.schemas import ExtractedRecord


def _valid_payload(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "document_type": "Email",
        "vendor_or_sender": "Northwind Support",
        "transaction_date": "2025-11-03",
        "total_amount": 2499.0,
        "currency": "inr",
        "category": "Refund",
        "summary": "Customer support email confirming a duplicate-charge refund.",
        "confidence_score": 8,
        "needs_human_review": False,
    }
    data.update(overrides)
    return data


def test_valid_record_normalizes_currency() -> None:
    record = ExtractedRecord.model_validate(_valid_payload())
    assert record.currency == "INR"
    assert record.document_type == "Email"


def test_invalid_category_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExtractedRecord.model_validate(_valid_payload(category="Entertainment"))


def test_invalid_document_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExtractedRecord.model_validate(_valid_payload(document_type="Spreadsheet"))


def test_invalid_confidence_score_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExtractedRecord.model_validate(_valid_payload(confidence_score=11))
    with pytest.raises(ValidationError):
        ExtractedRecord.model_validate(_valid_payload(confidence_score=0))


def test_missing_optional_date_becomes_none() -> None:
    record = ExtractedRecord.model_validate(_valid_payload(transaction_date=None))
    assert record.transaction_date is None


def test_blank_date_becomes_none() -> None:
    record = ExtractedRecord.model_validate(_valid_payload(transaction_date=""))
    assert record.transaction_date is None


def test_invalid_date_format_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExtractedRecord.model_validate(_valid_payload(transaction_date="03-11-2025"))


def test_impossible_calendar_date_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExtractedRecord.model_validate(_valid_payload(transaction_date="2025-02-30"))


def test_invalid_currency_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExtractedRecord.model_validate(_valid_payload(currency="RUPEES"))
