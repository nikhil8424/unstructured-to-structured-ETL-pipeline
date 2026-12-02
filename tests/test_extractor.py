"""Extractor tests with a fully mocked Gemini client."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from google.genai import _transformers

from src.extractor import (
    ExtractionError,
    PermanentExtractionError,
    _gemini_response_schema,
    extract_document,
)
from src.schemas import ExtractedRecord

VALID_JSON = """
{
  "document_type": "Email",
  "vendor_or_sender": "Northwind Support",
  "transaction_date": "2025-11-03",
  "total_amount": 2499.0,
  "currency": "INR",
  "category": "Refund",
  "summary": "Support email confirming a refund for a duplicate charge.",
  "confidence_score": 8,
  "needs_human_review": false
}
"""


def _mock_response(text: str = VALID_JSON, parsed: ExtractedRecord | None = None) -> SimpleNamespace:
    return SimpleNamespace(text=text, parsed=parsed)


def test_mock_gemini_success() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = _mock_response()

    with patch("src.extractor.genai.Client", return_value=mock_client):
        record = extract_document(
            file_bytes=b"From: support@example.com\nRefund INR 2499",
            filename="mail.txt",
            mime_type="text/plain",
            api_key="fake-key",
        )
    assert record.vendor_or_sender == "Northwind Support"
    assert record.category == "Refund"
    mock_client.models.generate_content.assert_called_once()


def test_missing_api_key_is_permanent() -> None:
    with pytest.raises(PermanentExtractionError, match="API key is missing"):
        extract_document(b"hello world document", "mail.txt", "text/plain", api_key="  ")


def test_mock_api_failure_raises_after_retries() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("503 unavailable")

    with patch("src.extractor.genai.Client", return_value=mock_client):
        with patch("src.extractor.time.sleep"):
            with pytest.raises(ExtractionError, match="after"):
                extract_document(
                    file_bytes=b"invoice-like text content here",
                    filename="mail.txt",
                    mime_type="text/plain",
                    api_key="fake-key",
                )
    assert mock_client.models.generate_content.call_count == 4  # initial + 3 retries


def test_retry_then_success() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        RuntimeError("429 rate limited"),
        _mock_response(),
    ]

    with patch("src.extractor.genai.Client", return_value=mock_client):
        with patch("src.extractor.time.sleep") as sleep:
            record = extract_document(
                file_bytes=b"enough text for an email document",
                filename="mail.txt",
                mime_type="text/plain",
                api_key="fake-key",
            )
    assert record.total_amount == 2499.0
    sleep.assert_called()
    assert mock_client.models.generate_content.call_count == 2


def test_invalid_json_is_not_retried() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = _mock_response(
        text='{"document_type": "Nope"}'
    )

    with patch("src.extractor.genai.Client", return_value=mock_client):
        with pytest.raises(PermanentExtractionError, match="schema"):
            extract_document(
                file_bytes=b"enough text for an email document",
                filename="mail.txt",
                mime_type="text/plain",
                api_key="fake-key",
            )
    assert mock_client.models.generate_content.call_count == 1


def test_authentication_error_is_not_retried() -> None:
    error = RuntimeError("401 unauthenticated invalid api key")
    error.status_code = 401  # type: ignore[attr-defined]
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = error

    with patch("src.extractor.genai.Client", return_value=mock_client):
        with pytest.raises(PermanentExtractionError):
            extract_document(
                file_bytes=b"enough text for an email document",
                filename="mail.txt",
                mime_type="text/plain",
                api_key="fake-key",
            )
    assert mock_client.models.generate_content.call_count == 1


def test_response_schema_omits_unsupported_gemini_keywords() -> None:
    schema = _gemini_response_schema()
    assert "additionalProperties" not in schema
    assert "additional_properties" not in schema

    for prop in schema["properties"].values():  # type: ignore[union-attr]
        assert isinstance(prop, dict)
        for forbidden in ("additionalProperties", "additional_properties", "default", "minLength", "maxLength"):
            assert forbidden not in prop

    transformed = _transformers.t_schema(None, schema)
    assert transformed is not None
    assert transformed.additional_properties is None
    assert "additional_properties" not in transformed.model_dump(exclude_none=True)


def test_config_passes_sanitized_response_schema() -> None:
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = _mock_response()

    with patch("src.extractor.genai.Client", return_value=mock_client):
        extract_document(
            file_bytes=b"From: support@example.com\nRefund INR 2499",
            filename="mail.txt",
            mime_type="text/plain",
            api_key="fake-key",
        )

    assert mock_client.models.generate_content.call_args.kwargs["model"] == "gemini-3.5-flash-lite"
    config = mock_client.models.generate_content.call_args.kwargs["config"]
    assert isinstance(config.response_schema, dict)
    assert "additionalProperties" not in config.response_schema
