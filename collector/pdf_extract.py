"""Local PDF text extraction and ~500-word chunking using PyMuPDF (Source S07)."""

from __future__ import annotations

import logging
from pathlib import Path

from collector.config import CollectorConfig
from collector.models import CorpusItem, RunLogEntry, utc_now_iso
from collector.normalize import collapse_whitespace, normalize_item

logger = logging.getLogger(__name__)


def chunk_words(text: str, words_per_chunk: int = 500) -> list[str]:
    """Split text into contiguous word chunks of approximately words_per_chunk words."""
    cleaned = collapse_whitespace(text)
    if not cleaned:
        return []
    words = cleaned.split(" ")
    if words_per_chunk <= 0:
        return [cleaned]
    return [
        " ".join(words[i : i + words_per_chunk])
        for i in range(0, len(words), words_per_chunk)
    ]


def extract_pdf_chunks(
    pdf_path: Path,
    *,
    source_id: str,
    source_name: str,
    words_per_chunk: int = 500,
    min_text_length: int = 20,
) -> tuple[list[CorpusItem], int]:
    """Extract text page-by-page from a single PDF and chunk into ~500-word passages."""
    import pymupdf

    items: list[CorpusItem] = []
    raw_chunks = 0

    with pymupdf.open(pdf_path) as doc:
        for page_index in range(len(doc)):
            page_num = page_index + 1
            page_text = doc[page_index].get_text("text") or ""
            passages = chunk_words(page_text, words_per_chunk=words_per_chunk)
            for chunk_idx, passage in enumerate(passages, start=1):
                raw_chunks += 1
                item = normalize_item(
                    source_id=source_id,
                    source_name=source_name,
                    text=passage,
                    item_type="document_chunk",
                    collection_method="pdf_extract",
                    url=f"{pdf_path.name}#page={page_num}",
                    date="",
                    city_hint="",
                    star_rating="",
                    native_id=f"{pdf_path.name}:p{page_num}:c{chunk_idx}",
                    min_text_length=min_text_length,
                )
                if item is not None:
                    items.append(item)

    return items, raw_chunks


def collect_pdf_documents(
    cfg: CollectorConfig,
    *,
    input_dir: str | Path | None = None,
    limit: int | None = None,
) -> tuple[list[CorpusItem], list[RunLogEntry]]:
    """Extract and chunk all local PDFs in input_dir (e.g. shareholder letters, transcripts)."""
    if not cfg.pdf.enabled:
        return [], []

    pdf_dir = Path(input_dir or cfg.pdf.input_dir)
    if not pdf_dir.exists():
        msg = f"PDF directory '{pdf_dir}' does not exist; skipping PDF source."
        logger.info(msg)
        return [], [
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id=cfg.pdf.source_id,
                source_name=cfg.pdf.source_name,
                method="pdf_extract",
                query=str(pdf_dir),
                items_fetched=0,
                items_kept=0,
                errors=msg,
            )
        ]

    pdf_files = sorted(pdf_dir.glob("*.pdf"))
    if not pdf_files:
        msg = f"No PDF files found in '{pdf_dir}'."
        logger.info(msg)
        return [], [
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id=cfg.pdf.source_id,
                source_name=cfg.pdf.source_name,
                method="pdf_extract",
                query=str(pdf_dir),
                items_fetched=0,
                items_kept=0,
                errors=msg,
            )
        ]

    all_items: list[CorpusItem] = []
    logs: list[RunLogEntry] = []

    for pdf_path in pdf_files:
        if limit is not None and len(all_items) >= limit:
            break
        try:
            file_items, raw_chunks = extract_pdf_chunks(
                pdf_path,
                source_id=cfg.pdf.source_id,
                source_name=cfg.pdf.source_name,
                words_per_chunk=cfg.pdf.chunk_words,
                min_text_length=cfg.general.min_text_length,
            )
            if limit is not None:
                file_items = file_items[: limit - len(all_items)]
            all_items.extend(file_items)
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=cfg.pdf.source_id,
                    source_name=cfg.pdf.source_name,
                    method="pdf_extract",
                    query=pdf_path.name,
                    items_fetched=raw_chunks,
                    items_kept=len(file_items),
                )
            )
        except Exception as exc:  # noqa: BLE001
            err = f"Failed to extract '{pdf_path.name}': {type(exc).__name__}: {exc}"
            logger.error(err)
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=cfg.pdf.source_id,
                    source_name=cfg.pdf.source_name,
                    method="pdf_extract",
                    query=pdf_path.name,
                    items_fetched=0,
                    items_kept=0,
                    errors=err,
                )
            )

    logger.info("PDF extractor finished: %d files -> %d chunks", len(pdf_files), len(all_items))
    return all_items, logs
