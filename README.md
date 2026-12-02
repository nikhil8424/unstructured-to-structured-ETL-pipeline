# Unstructured-to-Structured GenAI ETL Pipeline
https://unstructured-to-structured-etl-pipeline-e2frhgbb27nei3g39fwsyz.streamlit.app/


A multimodal Python application that turns messy business documents into validated, analysis-ready data.

The pipeline accepts customer-support emails, PDF invoices, and receipt images. **Gemini 3.5 Flash-Lite** extracts structured fields, **Pydantic** validates them, results are stored in **SQLite** and **CSV**, and a **Streamlit** dashboard provides spending analytics and a human-review queue.

This repository is designed as a complete Computer Science semester project: modular architecture, tests without a live API key, and a demonstration-ready UI.

## Problem statement

Finance and operations teams receive the same facts in incompatible formats: free-text emails, scanned receipts, and vendor PDFs. Manual copy-paste into spreadsheets is slow, error-prone, and hard to audit. The project automates **Extract–Transform–Load** for these unstructured sources while refusing to invent missing values.

## Project objectives

- Ingest `.txt`, `.eml`, `.pdf`, `.jpg`, `.jpeg`, and `.png` files.
- Use Gemini multimodal structured output (JSON + Pydantic schema).
- Validate dates, currency codes, categories, and confidence scores.
- Persist idempotent records in SQLite (`file_hash` UNIQUE) and regenerate CSV from the database.
- Visualize spend **per currency** (never mixed into one misleading total).
- Surface low-quality extractions in a human-review queue.
- Cover core modules with `pytest` using mocks (no Gemini key required for tests).

## Features

- Multi-file upload and batch processing
- SHA-256 duplicate detection
- Exponential backoff (max 3 retries) for transient Gemini errors
- Failed-file logging with traceback (`data/failed/error_log.txt`)
- Currency-aware BI charts and filters
- Database reset with confirmation
- Sample email, invoice PDF, and restaurant receipt for demos

## System architecture

```
DOCUMENT INPUT
      |
      v
1. INGESTION        detect type, validate extension, read bytes, hash
      |
      v
2. TRANSFORMATION   Gemini 3.5 Flash-Lite multimodal extraction (structured JSON)
      |
      v
3. VALIDATION       Pydantic ExtractedRecord (+ quality flags)
      |
      +-- valid --> 4. LOAD     SQLite (source of truth) + CSV export
      |
      +-- invalid --> FAILED    error_log.txt (does not stop the batch)
      |
      v
5. BI DASHBOARD     Streamlit metrics, charts, filters, human review
```

Business logic lives in `src/`. `app.py` is UI-only.

## ETL workflow

1. User uploads one or more documents and provides a Gemini API key.
2. Each file is validated (extension, emptiness, PDF header, image integrity).
3. SHA-256 is compared with existing rows; duplicates are skipped.
4. Gemini returns JSON matching `ExtractedRecord`.
5. Extra quality rules may set `needs_human_review` without changing amounts or vendors.
6. Valid rows are inserted; CSV is rewritten from SQLite.
7. Failures are logged; remaining files continue.

**Statuses:** `PROCESSED`, `SKIPPED_DUPLICATE`, `FAILED`, `NEEDS_HUMAN_REVIEW`.

## Technology stack

| Component | Technology |
|-----------|------------|
| Language | Python 3.10+ |
| AI model | Gemini 3.5 Flash-Lite |
| AI SDK | `google-genai` |
| Validation | Pydantic v2 |
| Data | Pandas |
| Database | SQLite3 |
| UI | Streamlit |
| Images | Pillow |
| Config | python-dotenv |
| Tests | pytest |

No JavaScript, React, Node.js, or separate HTML/CSS frontend.

## Folder structure

```
genai/
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── src/
│   ├── __init__.py
│   ├── schemas.py
│   ├── extractor.py
│   ├── loader.py
│   ├── pipeline.py
│   ├── validators.py
│   ├── utils.py
│   └── config.py
├── data/
│   ├── raw/
│   ├── processed/      # etl.db, clean_records.csv
│   └── failed/         # error_log.txt
├── tests/
├── scripts/
│   └── generate_samples.py
└── sample_documents/
    ├── sample_email.txt
    ├── sample_invoice.pdf
    └── sample_receipt.jpg
```

## Installation

```bash
python -m venv venv
```

Windows:

```bash
venv\Scripts\activate
```

macOS / Linux:

```bash
source venv/bin/activate
```

```bash
pip install -r requirements.txt
```

## Gemini API key configuration

1. Create a key in [Google AI Studio](https://aistudio.google.com/apikey).
2. Copy `.env.example` to `.env`:

```bash
GEMINI_API_KEY=your_actual_api_key
```

The Streamlit sidebar also accepts a manual override. Keys are never printed in logs or the UI.

## Running the application

```bash
streamlit run app.py
```

Open the local URL shown in the terminal (typically `http://localhost:8501`).

Demo path:

1. Confirm the API key status in the sidebar.
2. On **Run ETL Pipeline**, upload files from `sample_documents/`.
3. Click **Process Files**.
4. Inspect the preview table and JSON.
5. Switch to **BI Analytics Dashboard** for currency-wise spend, charts, and the review queue.
6. Download `clean_records.csv` if needed.

## Running tests

Unit tests mock Gemini. No live API key is required.

```bash
pytest -q
```

## Database schema

Table `records` in `data/processed/etl.db`:

| Column | Type |
|--------|------|
| id | INTEGER PRIMARY KEY |
| file_hash | TEXT UNIQUE |
| source_filename | TEXT |
| document_type | TEXT |
| vendor_or_sender | TEXT |
| transaction_date | TEXT (YYYY-MM-DD or NULL) |
| total_amount | REAL |
| currency | TEXT (ISO 4217) |
| category | TEXT |
| summary | TEXT |
| confidence_score | INTEGER 1–10 |
| needs_human_review | INTEGER 0/1 |
| processed_at | TEXT (UTC ISO-8601) |

## Sample workflow

| File | Expected category | Notes |
|------|-------------------|--------|
| `sample_email.txt` | Refund | Duplicate software license refund in INR |
| `sample_invoice.pdf` | Software | Horizon Labs NovaDesk Pro subscription |
| `sample_receipt.jpg` | Food | Saffron & Sage Cafe, Bengaluru, INR 535.50 |

All names, GSTINs, and amounts are fictional.

Regenerate samples:

```bash
python scripts/generate_samples.py
```

## Screenshots

Add demonstration screenshots here after running Streamlit:

- ETL tab after a successful batch
- BI dashboard with category and vendor charts
- Human review expander for a flagged record

## Limitations

- Extraction quality depends on Gemini and document clarity.
- Handwritten or extremely blurry receipts may be flagged for review.
- The dashboard does not edit stored records (by design).
- A network connection and valid API key are required for live extraction.
- Very large PDFs may hit model or timeout limits.

## Future enhancements

- Optional human-in-the-loop correction form that writes audited updates
- Multi-page invoice line-item extraction
- Role-based access and encrypted key storage
- Export to Parquet / warehouse loaders
- Batch processing from a watched `data/raw` folder

## Academic notes

During a viva or demo, walk through `src/pipeline.py` (orchestration), `src/extractor.py` (Gemini structured outputs), `src/schemas.py` (validation rules), and `app.py` (currency-safe analytics). Emphasize idempotency via `file_hash` and isolation of per-file failures.
"# unstructured-to-structured-ETL-pipeline" 
"# unstructured-to-structured-ETL-pipeline" 
