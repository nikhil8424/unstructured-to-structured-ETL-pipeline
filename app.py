"""Streamlit Business Intelligence UI for the GenAI ETL pipeline."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from src.config import CSV_PATH, get_api_key
from src.loader import export_csv, initialize_database, records_to_dataframe, reset_database
from src.pipeline import UploadedDocument, process_documents
from src.schemas import CATEGORIES, DOCUMENT_TYPES, ProcessingStatus

st.set_page_config(
    page_title="GenAI ETL Pipeline",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

STATUS_COLORS = {
    ProcessingStatus.PROCESSED: "✅",
    ProcessingStatus.SKIPPED_DUPLICATE: "⏭️",
    ProcessingStatus.FAILED: "❌",
    ProcessingStatus.NEEDS_HUMAN_REVIEW: "🧐",
}


def _load_data() -> pd.DataFrame:
    initialize_database()
    return records_to_dataframe()


def _api_status(api_key: str | None) -> tuple[str, str]:
    if api_key:
        return "connected", "Gemini API key configured"
    return "missing", "No API key configured"


def render_sidebar() -> str | None:
    with st.sidebar:
        st.markdown("## 📄 GenAI ETL")
        st.caption("Unstructured → Structured document pipeline")
        st.divider()

        env_key = get_api_key()
        st.markdown("### Gemini configuration")
        override = st.text_input(
            "Gemini API key",
            type="password",
            placeholder="Paste key to override .env",
            help="Loaded from GEMINI_API_KEY in .env when left blank.",
        )
        api_key = get_api_key(override)
        status, message = _api_status(api_key)
        if status == "connected":
            source = "sidebar override" if override.strip() else ".env"
            st.success(f"{message} ({source})")
        else:
            st.error(message)
        if env_key and not override.strip():
            st.caption("Using GEMINI_API_KEY from the environment.")

        st.divider()
        st.markdown("### Data management")
        if "confirm_reset" not in st.session_state:
            st.session_state.confirm_reset = False
        if st.button("Reset database", type="secondary", use_container_width=True):
            st.session_state.confirm_reset = True
        if st.session_state.confirm_reset:
            st.warning("This deletes all SQLite records and regenerates an empty CSV.")
            col_a, col_b = st.columns(2)
            with col_a:
                if st.button("Confirm reset", type="primary", use_container_width=True):
                    reset_database()
                    st.session_state.confirm_reset = False
                    st.success("Database reset complete.")
                    st.rerun()
            with col_b:
                if st.button("Cancel", use_container_width=True):
                    st.session_state.confirm_reset = False
                    st.rerun()

        st.divider()
        st.markdown("### About")
        st.markdown(
            "Semester project: multimodal ETL using **Gemini 3.5 Flash-Lite**, "
            "**Pydantic** validation, **SQLite**, and a **Streamlit** BI dashboard."
        )
        st.caption("Supported: .txt .eml .pdf .jpg .jpeg .png")
    return api_key


def render_etl_tab(api_key: str | None) -> None:
    st.header("Document Processing Pipeline")
    st.write(
        "Upload customer emails, invoices, and receipts. Gemini extracts structured "
        "fields, Pydantic validates them, and results are stored in SQLite and CSV."
    )

    uploads = st.file_uploader(
        "Upload documents",
        type=["txt", "eml", "pdf", "jpg", "jpeg", "png"],
        accept_multiple_files=True,
    )

    process = st.button("Process Files", type="primary", disabled=not uploads)

    if process:
        if not api_key:
            st.error("Add a Gemini API key in the sidebar or .env before processing.")
            return
        documents = [
            UploadedDocument(filename=item.name, content=item.getvalue())
            for item in uploads
        ]
        progress = st.progress(0.0, text="Starting pipeline…")
        status_box = st.status("Processing documents…", expanded=True)

        def on_progress(index: int, total: int, filename: str) -> None:
            progress.progress(index / total, text=f"Processing {index}/{total}: {filename}")
            status_box.write(f"Working on **{filename}** ({index} of {total})")

        run = process_documents(documents, api_key=api_key, progress_callback=on_progress)
        progress.progress(1.0, text="Pipeline complete")
        status_box.update(label="Pipeline finished", state="complete")

        metric_cols = st.columns(4)
        metric_cols[0].metric("Successfully processed", run.processed_count)
        metric_cols[1].metric("Duplicates skipped", run.skipped_count)
        metric_cols[2].metric("Failed files", run.failed_count)
        metric_cols[3].metric("Needs human review", run.review_count)

        result_rows = []
        for item in run.results:
            result_rows.append(
                {
                    "file": item.filename,
                    "status": f"{STATUS_COLORS.get(item.status, '')} {item.status}",
                    "vendor": item.record.vendor_or_sender if item.record else "",
                    "amount": item.record.total_amount if item.record else None,
                    "currency": item.record.currency if item.record else "",
                    "error": item.error or "",
                }
            )
        st.subheader("Batch results")
        st.dataframe(pd.DataFrame(result_rows), use_container_width=True, hide_index=True)

        extracted = [item.record.model_dump() for item in run.results if item.record]
        if extracted:
            st.subheader("Extracted records preview")
            st.dataframe(pd.DataFrame(extracted), use_container_width=True, hide_index=True)
            names = [item.filename for item in run.results if item.record]
            selected = st.selectbox("JSON preview", names)
            chosen = next(item for item in run.results if item.filename == selected and item.record)
            st.json(chosen.record.model_dump())

        failed = [item for item in run.results if item.status == ProcessingStatus.FAILED]
        if failed:
            with st.expander("Failed files"):
                for item in failed:
                    st.error(f"{item.filename}: {item.error}")

    st.divider()
    _download_csv()


def _download_csv() -> None:
    csv_path = export_csv()
    if csv_path.exists() and csv_path.stat().st_size > 0:
        st.download_button(
            "Download clean_records.csv",
            data=csv_path.read_bytes(),
            file_name="clean_records.csv",
            mime="text/csv",
        )
    else:
        st.caption("CSV export will appear here after the first successful insert.")


def _apply_filters(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        st.info("No records in SQLite yet. Run the ETL pipeline first.")
        return frame

    col1, col2, col3 = st.columns(3)
    col4, col5 = st.columns(2)

    doc_types = sorted(frame["document_type"].dropna().unique().tolist()) or list(DOCUMENT_TYPES)
    categories = sorted(frame["category"].dropna().unique().tolist()) or list(CATEGORIES)
    currencies = sorted(frame["currency"].dropna().unique().tolist())

    with col1:
        selected_types = st.multiselect("Document type", doc_types, default=doc_types)
    with col2:
        selected_categories = st.multiselect("Category", categories, default=categories)
    with col3:
        selected_currencies = st.multiselect("Currency", currencies, default=currencies)

    parsed_dates = pd.to_datetime(frame["transaction_date"], errors="coerce")
    valid_dates = parsed_dates.dropna()
    with col4:
        if valid_dates.empty:
            start_date, end_date = date.today(), date.today()
            st.caption("No valid transaction dates to filter.")
        else:
            min_d = valid_dates.min().date()
            max_d = valid_dates.max().date()
            date_range = st.date_input(
                "Transaction date range",
                value=(min_d, max_d),
                min_value=min_d,
                max_value=max_d,
            )
            if isinstance(date_range, tuple) and len(date_range) == 2:
                start_date, end_date = date_range
            else:
                start_date, end_date = min_d, max_d
    with col5:
        review_filter = st.selectbox(
            "Human review status",
            ["All", "Needs review", "Clean"],
        )

    filtered = frame.copy()
    filtered["_tx_date"] = pd.to_datetime(filtered["transaction_date"], errors="coerce")
    if selected_types:
        filtered = filtered[filtered["document_type"].isin(selected_types)]
    if selected_categories:
        filtered = filtered[filtered["category"].isin(selected_categories)]
    if selected_currencies:
        filtered = filtered[filtered["currency"].isin(selected_currencies)]
    if not valid_dates.empty:
        filtered = filtered[
            filtered["_tx_date"].isna()
            | (
                (filtered["_tx_date"].dt.date >= start_date)
                & (filtered["_tx_date"].dt.date <= end_date)
            )
        ]
    if review_filter == "Needs review":
        filtered = filtered[filtered["needs_human_review"] == True]  # noqa: E712
    elif review_filter == "Clean":
        filtered = filtered[filtered["needs_human_review"] == False]  # noqa: E712
    return filtered.drop(columns=["_tx_date"], errors="ignore")


def render_dashboard_tab() -> None:
    st.header("Business Intelligence Dashboard")
    st.caption("SQLite is the source of truth. Amounts are never summed across currencies.")

    frame = _load_data()
    filtered = _apply_filters(frame)
    if frame.empty:
        return

    currencies = sorted(filtered["currency"].dropna().unique().tolist()) if not filtered.empty else []
    spend_parts = []
    for currency in currencies:
        total = float(filtered.loc[filtered["currency"] == currency, "total_amount"].sum())
        spend_parts.append(f"{currency} {total:,.2f}")
    spend_display = " · ".join(spend_parts) if spend_parts else "0.00"

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total spend (by currency)", spend_display)
    m2.metric("Files processed", int(len(filtered)))
    m3.metric(
        "Flagged for human review",
        int(filtered["needs_human_review"].sum()) if not filtered.empty else 0,
    )
    avg_conf = float(filtered["confidence_score"].mean()) if not filtered.empty else 0.0
    m4.metric("Average confidence", f"{avg_conf:.1f} / 10")

    if filtered.empty:
        st.warning("No records match the current filters.")
        return

    chart_left, chart_right = st.columns(2)
    with chart_left:
        st.subheader("Spend by category")
        _currency_aware_bar(filtered, "category", "Spend by category")
    with chart_right:
        st.subheader("Document distribution")
        dist = filtered["document_type"].value_counts().rename_axis("document_type").reset_index(name="count")
        st.bar_chart(dist, x="document_type", y="count", use_container_width=True)

    st.subheader("Transaction trends")
    dated = filtered.dropna(subset=["transaction_date"]).copy()
    dated["transaction_date"] = pd.to_datetime(dated["transaction_date"], errors="coerce")
    dated = dated.dropna(subset=["transaction_date"])
    if dated.empty:
        st.info("No dated transactions to plot.")
    else:
        _currency_aware_line(dated)

    st.subheader("Vendor analysis")
    _currency_aware_bar(filtered, "vendor_or_sender", "Spend by vendor")

    st.subheader("Records")
    display_cols = [
        "source_filename",
        "document_type",
        "vendor_or_sender",
        "transaction_date",
        "total_amount",
        "currency",
        "category",
        "confidence_score",
        "needs_human_review",
        "summary",
    ]
    st.dataframe(filtered[display_cols], use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Human review queue")
    review = filtered[filtered["needs_human_review"] == True]  # noqa: E712
    if review.empty:
        st.success("No records currently require human review.")
        return

    st.write("Inspect flagged extractions. Records are not modified from this screen.")
    for _, row in review.iterrows():
        title = f"{row['source_filename']} · confidence {row['confidence_score']}/10"
        with st.expander(title):
            suspicious = _suspicious_fields(row)
            cols = st.columns(3)
            cols[0].write(f"**Vendor / sender:** {row['vendor_or_sender']}")
            cols[1].write(f"**Amount:** {row['currency']} {row['total_amount']}")
            cols[2].write(f"**Date:** {row['transaction_date'] or 'Missing'}")
            st.write(f"**Category:** {row['category']}")
            st.write(f"**Summary:** {row['summary']}")
            if suspicious:
                st.warning("Fields to inspect: " + ", ".join(suspicious))
            else:
                st.info("Flagged by the model or quality gate. Review the original document.")


def _currency_aware_bar(frame: pd.DataFrame, group_col: str, title: str) -> None:
    if frame.empty:
        st.info(f"No data for {title.lower()}.")
        return
    grouped = (
        frame.groupby([group_col, "currency"], as_index=False)["total_amount"]
        .sum()
        .rename(columns={"total_amount": "total_amount"})
    )
    pivot = grouped.pivot(index=group_col, columns="currency", values="total_amount").fillna(0)
    st.bar_chart(pivot, use_container_width=True)


def _currency_aware_line(dated: pd.DataFrame) -> None:
    trend = dated.copy()
    trend["date"] = trend["transaction_date"].dt.date
    grouped = trend.groupby(["date", "currency"], as_index=False)["total_amount"].sum()
    pivot = grouped.pivot(index="date", columns="currency", values="total_amount").fillna(0)
    st.line_chart(pivot, use_container_width=True)


def _suspicious_fields(row: pd.Series) -> list[str]:
    flags: list[str] = []
    if not row.get("transaction_date"):
        flags.append("transaction_date missing")
    if float(row.get("total_amount") or 0) <= 0 and row.get("document_type") != "Email":
        flags.append("total_amount is 0")
    if str(row.get("vendor_or_sender", "")).lower() in {"unknown", "n/a"}:
        flags.append("vendor_or_sender uncertain")
    if int(row.get("confidence_score") or 10) < 5:
        flags.append("low confidence")
    return flags


def main() -> None:
    api_key = render_sidebar()
    tab_etl, tab_bi = st.tabs(["Run ETL Pipeline", "BI Analytics Dashboard"])
    with tab_etl:
        render_etl_tab(api_key)
    with tab_bi:
        render_dashboard_tab()


if __name__ == "__main__":
    main()
