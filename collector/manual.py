"""Manual CSV validator and merger (Sources S02 fallback, S05, S06, S08, S10)."""

from __future__ import annotations

import csv
import logging
from pathlib import Path

from collector.config import CollectorConfig
from collector.models import CORPUS_COLUMNS, CorpusItem, RunLogEntry, utc_now_iso
from collector.normalize import normalize_item

logger = logging.getLogger(__name__)

_REQUIRED_MANUAL_COLUMNS = {"source_id", "source_name", "text"}


def collect_manual_imports(
    cfg: CollectorConfig,
    *,
    input_path: str | Path | None = None,
    limit: int | None = None,
) -> tuple[list[CorpusItem], list[RunLogEntry]]:
    """Validate and normalize rows from manual_import.csv, tagging collection_method='manual'."""
    if not cfg.manual.enabled:
        return [], []

    csv_path = Path(input_path or cfg.manual.input_path)
    if not csv_path.exists():
        msg = f"Manual import file '{csv_path}' not found; skipping manual source."
        logger.info(msg)
        return [], [
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id="MANUAL",
                source_name="Manual Import CSV",
                method="manual",
                query=str(csv_path),
                items_fetched=0,
                items_kept=0,
                errors=msg,
            )
        ]

    items: list[CorpusItem] = []
    fetched = 0
    invalid_rows = 0

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = set(reader.fieldnames or [])
        missing = _REQUIRED_MANUAL_COLUMNS - fieldnames
        if missing:
            err = f"manual_import.csv missing required columns: {sorted(missing)}"
            logger.error(err)
            return [], [
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id="MANUAL",
                    source_name="Manual Import CSV",
                    method="manual",
                    query=str(csv_path),
                    items_fetched=0,
                    items_kept=0,
                    errors=err,
                )
            ]

        extra_cols = fieldnames - set(CORPUS_COLUMNS)
        if extra_cols:
            logger.warning("Ignoring unexpected columns in %s: %s", csv_path, sorted(extra_cols))

        for row in reader:
            if limit is not None and len(items) >= limit:
                break
            fetched += 1

            source_id = str(row.get("source_id") or "").strip()
            source_name = str(row.get("source_name") or "").strip()
            raw_text = str(row.get("text") or "").strip()
            if not source_id or not source_name or not raw_text:
                invalid_rows += 1
                continue

            item = normalize_item(
                source_id=source_id,
                source_name=source_name,
                text=raw_text,
                item_type=str(row.get("item_type") or "manual_item").strip() or "manual_item",
                collection_method="manual",
                url=str(row.get("url") or "").strip(),
                date=str(row.get("date") or "").strip(),
                city_hint=str(row.get("city_hint") or "").strip(),
                star_rating=str(row.get("star_rating") or "").strip(),
                native_id=str(row.get("id") or "").strip() or None,
                min_text_length=cfg.general.min_text_length,
            )
            if item is not None:
                items.append(item)
            else:
                invalid_rows += 1

    err_msg = f"Skipped {invalid_rows} invalid/short rows" if invalid_rows else ""
    log = RunLogEntry(
        timestamp=utc_now_iso(),
        source_id="MANUAL",
        source_name="Manual Import CSV",
        method="manual",
        query=str(csv_path),
        items_fetched=fetched,
        items_kept=len(items),
        errors=err_msg,
    )
    logger.info("Manual import finished: fetched=%d, kept=%d", fetched, len(items))
    return items, [log]
