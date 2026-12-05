"""Exact and near-duplicate deduplication plus idempotent corpus CSV I/O."""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Iterable

from rapidfuzz import fuzz

from collector.models import (
    CORPUS_COLUMNS,
    RUN_LOG_COLUMNS,
    CorpusItem,
    DropRecord,
    RunLogEntry,
)
from collector.normalize import normalize_for_similarity

logger = logging.getLogger(__name__)


def _sort_key_earliest(item: CorpusItem) -> tuple[str, str, str]:
    """Sort key that places earliest dated items first (missing dates sort last)."""
    date_key = item.date if item.date else "9999-99-99"
    collected_key = item.collected_at if item.collected_at else "9999-99-99"
    return (date_key, collected_key, item.id)


def deduplicate_items(
    items: Iterable[CorpusItem],
    *,
    existing_items: Iterable[CorpusItem] = (),
    similarity_threshold: float = 0.90,
) -> tuple[list[CorpusItem], list[DropRecord]]:
    """Deduplicate items by exact ID and within-source near-duplicate similarity.

    Existing items are always preserved first (making reruns idempotent).
    Among new items, earliest-dated items are kept first.
    Near-duplicates are checked only within the same source_id using rapidfuzz.fuzz.ratio.
    """
    threshold_pct = similarity_threshold * 100.0
    kept_existing = list(existing_items)
    new_sorted = sorted(items, key=_sort_key_earliest)

    seen_ids: set[str] = set()
    # Map source_id -> list of (item_id, normalized_text) for fast within-source comparison.
    by_source: dict[str, list[tuple[str, str]]] = {}

    for item in kept_existing:
        seen_ids.add(item.id)
        by_source.setdefault(item.source_id, []).append(
            (item.id, normalize_for_similarity(item.text))
        )

    kept_new: list[CorpusItem] = []
    drops: list[DropRecord] = []

    for item in new_sorted:
        if item.id in seen_ids:
            drop = DropRecord(
                dropped_id=item.id,
                kept_id=item.id,
                source_id=item.source_id,
                reason="exact_id",
                similarity=1.0,
            )
            drops.append(drop)
            logger.info(
                "Dropped exact duplicate id=%s source=%s",
                item.id,
                item.source_id,
            )
            continue

        norm_text = normalize_for_similarity(item.text)
        source_bucket = by_source.setdefault(item.source_id, [])

        matched_id: str | None = None
        matched_score: float = 0.0
        for existing_id, existing_norm in source_bucket:
            score = fuzz.ratio(norm_text, existing_norm)
            if score > threshold_pct:
                matched_id = existing_id
                matched_score = round(score / 100.0, 4)
                break

        if matched_id is not None:
            drop = DropRecord(
                dropped_id=item.id,
                kept_id=matched_id,
                source_id=item.source_id,
                reason="near_duplicate",
                similarity=matched_score,
            )
            drops.append(drop)
            logger.info(
                "Dropped near-duplicate id=%s matched=%s source=%s similarity=%.4f",
                item.id,
                matched_id,
                item.source_id,
                matched_score,
            )
            continue

        seen_ids.add(item.id)
        source_bucket.append((item.id, norm_text))
        kept_new.append(item)

    return kept_existing + kept_new, drops


def load_corpus(path: str | Path) -> list[CorpusItem]:
    """Load existing CorpusItems from corpus.csv if the file exists."""
    csv_path = Path(path)
    if not csv_path.exists():
        return []

    items: list[CorpusItem] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if row.get("id"):
                items.append(CorpusItem.from_csv_row(row))
    return items


def save_corpus(items: Iterable[CorpusItem], path: str | Path) -> None:
    """Write CorpusItems to corpus.csv with the canonical column order."""
    csv_path = Path(path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CORPUS_COLUMNS)
        writer.writeheader()
        for item in items:
            writer.writerow(item.to_csv_row())


def append_run_log(entries: Iterable[RunLogEntry], path: str | Path) -> None:
    """Append RunLogEntry rows to run_log.csv, writing header if needed."""
    csv_path = Path(path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = csv_path.exists() and csv_path.stat().st_size > 0
    with csv_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=RUN_LOG_COLUMNS)
        if not file_exists:
            writer.writeheader()
        for entry in entries:
            writer.writerow(entry.to_csv_row())
