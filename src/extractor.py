"""Gemini 3.5 Flash-Lite multimodal extraction engine."""

from __future__ import annotations

import email
import io
import logging
import time
from email.message import Message

from google import genai
from google.genai import types
from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError

from src.config import (
    GEMINI_MODEL,
    GEMINI_TEMPERATURE,
    GEMINI_TIMEOUT_MS,
    MAX_RETRIES,
    RETRY_BASE_SECONDS,
    SYSTEM_INSTRUCTION,
)
from src.schemas import ExtractedRecord
from src.utils import decode_text, document_type_for, mime_type_for, normalize_extension

logger = logging.getLogger(__name__)


class ExtractionError(RuntimeError):
    """Raised when Gemini extraction cannot produce a valid record."""


class PermanentExtractionError(ExtractionError):
    """Authentication, permission, or schema errors that should not be retried."""


def extract_document(
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    api_key: str,
) -> ExtractedRecord:
    """Extract a validated ExtractedRecord from document bytes using Gemini.

    Args:
        file_bytes: Raw uploaded file content.
        filename: Original filename used for type routing.
        mime_type: Declared MIME type of the upload.
        api_key: Gemini API key. Never logged in full.

    Returns:
        A Pydantic-validated ExtractedRecord.

    Raises:
        PermanentExtractionError: For missing keys, auth failures, or invalid schema.
        ExtractionError: For exhausted retries or other Gemini failures.
    """
    if not api_key or not api_key.strip():
        raise PermanentExtractionError(
            "Gemini API key is missing. Add GEMINI_API_KEY to .env or enter it in the sidebar."
        )

    expected_type = document_type_for(filename)
    user_prompt = _build_user_prompt(filename, expected_type)
    contents = _build_contents(file_bytes, filename, mime_type, user_prompt)

    last_error: Exception | None = None
    attempts = MAX_RETRIES + 1
    for attempt in range(1, attempts + 1):
        try:
            record = _call_gemini(api_key=api_key.strip(), contents=contents)
            if record.document_type != expected_type:
                logger.info(
                    "Model document_type=%s differed from file-based type=%s; keeping model value.",
                    record.document_type,
                    expected_type,
                )
            return record
        except PermanentExtractionError:
            raise
        except ValidationError as exc:
            raise PermanentExtractionError(
                f"Extracted JSON failed schema validation: {exc.errors()}"
            ) from exc
        except Exception as exc:
            last_error = exc
            if _is_permanent_error(exc):
                raise PermanentExtractionError(_safe_error_message(exc)) from exc
            if attempt >= attempts:
                break
            delay = RETRY_BASE_SECONDS * (2 ** (attempt - 1))
            logger.warning(
                "Transient Gemini error on attempt %s/%s for %s; retrying in %.1fs.",
                attempt,
                attempts,
                filename,
                delay,
            )
            time.sleep(delay)

    raise ExtractionError(
        f"Gemini extraction failed for {filename} after {attempts} attempts: "
        f"{_safe_error_message(last_error)}"
    )


_UNSUPPORTED_GEMINI_SCHEMA_KEYS: frozenset[str] = frozenset(
    {
        "additionalProperties",
        "additional_properties",
        "$schema",
        "default",
        "minLength",
        "maxLength",
        "min_length",
        "max_length",
    }
)


def _strip_unsupported_schema_keys(node: object) -> object:
    """Recursively remove JSON Schema keywords rejected by Gemini's response_schema."""
    if isinstance(node, dict):
        cleaned: dict[str, object] = {}
        for key, value in node.items():
            if key in _UNSUPPORTED_GEMINI_SCHEMA_KEYS:
                continue
            if key in {"properties", "$defs", "defs"} and isinstance(value, dict):
                cleaned[key] = {
                    prop_name: _strip_unsupported_schema_keys(prop_schema)
                    for prop_name, prop_schema in value.items()
                }
            else:
                cleaned[key] = _strip_unsupported_schema_keys(value)
        return cleaned
    if isinstance(node, list):
        return [_strip_unsupported_schema_keys(item) for item in node]
    return node


def _gemini_response_schema() -> dict[str, object]:
    """Build a Gemini-compatible response_schema dictionary from ExtractedRecord."""
    schema = _strip_unsupported_schema_keys(ExtractedRecord.model_json_schema())
    if not isinstance(schema, dict):
        raise TypeError("Expected JSON schema root to be a dictionary.")
    return schema


def _call_gemini(api_key: str, contents: list[object]) -> ExtractedRecord:
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
    )
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=GEMINI_TEMPERATURE,
            response_mime_type="application/json",
            response_schema=_gemini_response_schema(),
        ),
    )
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, ExtractedRecord):
        return parsed
    text = (getattr(response, "text", None) or "").strip()
    if text:
        return ExtractedRecord.model_validate_json(text)
    if isinstance(parsed, dict):
        return ExtractedRecord.model_validate(parsed)
    raise ExtractionError("Gemini returned an empty response.")


def _build_contents(
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    user_prompt: str,
) -> list[object]:
    extension = normalize_extension(filename)
    resolved_mime = mime_type or mime_type_for(filename)

    if extension in {".txt", ".eml"}:
        body = _prepare_email_text(file_bytes, extension)
        return [f"{user_prompt}\n\n--- DOCUMENT TEXT ---\n{body}"]

    if extension == ".pdf":
        return [
            user_prompt,
            types.Part.from_bytes(data=file_bytes, mime_type="application/pdf"),
        ]

    if extension in {".jpg", ".jpeg", ".png"}:
        _open_image(file_bytes)
        return [
            user_prompt,
            types.Part.from_bytes(data=file_bytes, mime_type=resolved_mime),
        ]

    raise PermanentExtractionError(f"Unsupported document type for extraction: {extension}")


def _prepare_email_text(file_bytes: bytes, extension: str) -> str:
    raw_text = decode_text(file_bytes)
    if extension != ".eml":
        return raw_text
    try:
        message: Message = email.message_from_string(raw_text)
    except Exception:
        return raw_text

    headers = [
        f"From: {message.get('From', '')}",
        f"To: {message.get('To', '')}",
        f"Date: {message.get('Date', '')}",
        f"Subject: {message.get('Subject', '')}",
    ]
    body_parts: list[str] = []
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    body_parts.append(decode_text(payload))
                elif isinstance(payload, str):
                    body_parts.append(payload)
    else:
        payload = message.get_payload(decode=True)
        if isinstance(payload, bytes):
            body_parts.append(decode_text(payload))
        else:
            body_parts.append(str(message.get_payload() or ""))
    return "\n".join(headers) + "\n\n" + "\n".join(body_parts)


def _open_image(file_bytes: bytes) -> None:
    try:
        with Image.open(io.BytesIO(file_bytes)) as image:
            image.load()
    except UnidentifiedImageError as exc:
        raise PermanentExtractionError("Unable to open the receipt image.") from exc
    except OSError as exc:
        raise PermanentExtractionError(f"Corrupted image: {exc}") from exc


def _build_user_prompt(filename: str, expected_type: str) -> str:
    return (
        f"Extract structured business data from this document.\n"
        f"Original filename: {filename}\n"
        f"Expected document_type based on file extension: {expected_type}\n"
        "Rules:\n"
        "- Use only facts present in the document.\n"
        "- Never invent vendor names, amounts, dates, or currencies.\n"
        "- If an amount is not present, set total_amount to 0.0.\n"
        "- If a date is not present, set transaction_date to null.\n"
        "- currency must be a 3-letter ISO code. If unspecified, infer only from "
        "explicit symbols such as ₹, $, €; otherwise use the document's stated code "
        "or INR for rupee/₹, USD for $, EUR for €. If still unknown, use USD and "
        "set needs_human_review to true.\n"
        "- category must be one of: Travel, Food, Software, Office Supplies, Refund, Other.\n"
        "- summary must be a single factual sentence.\n"
        "- confidence_score is an integer from 1 to 10.\n"
        "- Set needs_human_review true for blurry, incomplete, or ambiguous documents.\n"
    )


def _is_permanent_error(exc: Exception) -> bool:
    status = _error_status(exc)
    if status in {400, 401, 403, 404}:
        return True
    name = type(exc).__name__.lower()
    message = str(exc).lower()
    if "unauthenticated" in message or "invalid api key" in message or "permission" in name:
        return True
    if "api_key" in message and ("invalid" in message or "missing" in message):
        return True
    return False


def _error_status(exc: Exception) -> int | None:
    for attr in ("status_code", "code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    return None


def _safe_error_message(exc: Exception | None) -> str:
    if exc is None:
        return "Unknown Gemini error"
    text = str(exc)
    # Strip anything that looks like a long key token from exception text.
    lowered = text.lower()
    if "key=" in lowered or "api_key" in lowered:
        return f"{type(exc).__name__}: Gemini API request failed (details omitted)."
    return f"{type(exc).__name__}: {text[:400]}"
