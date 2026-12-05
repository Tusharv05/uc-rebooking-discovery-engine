"""Shared data schemas and constants for the collector package."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

CORPUS_COLUMNS: tuple[str, ...] = (
    "id",
    "source_id",
    "source_name",
    "url",
    "date",
    "city_hint",
    "star_rating",
    "text",
    "language_hint",
    "item_type",
    "uc_mentioned",
    "collection_method",
    "collected_at",
)

RUN_LOG_COLUMNS: tuple[str, ...] = (
    "timestamp",
    "source_id",
    "source_name",
    "method",
    "query",
    "items_fetched",
    "items_kept",
    "errors",
)

COMPLIANCE_LOG_COLUMNS: tuple[str, ...] = (
    "source_id",
    "source_name",
    "method",
    "terms_checked",
    "date_checked",
    "clause_or_note",
    "decision",
    "reason",
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(slots=True)
class CorpusItem:
    """A single normalized, PII-free text item stored in corpus.csv."""

    id: str
    source_id: str
    source_name: str
    url: str
    date: str
    city_hint: str
    star_rating: str
    text: str
    language_hint: str
    item_type: str
    uc_mentioned: bool
    collection_method: str
    collected_at: str

    def to_csv_row(self) -> dict[str, Any]:
        """Serialize item to a dict matching CORPUS_COLUMNS."""
        row = asdict(self)
        row["uc_mentioned"] = "true" if self.uc_mentioned else "false"
        return row

    @classmethod
    def from_csv_row(cls, row: dict[str, str]) -> "CorpusItem":
        """Deserialize a CSV row dict into a CorpusItem."""
        raw_uc = str(row.get("uc_mentioned", "")).strip().lower()
        return cls(
            id=row.get("id", "").strip(),
            source_id=row.get("source_id", "").strip(),
            source_name=row.get("source_name", "").strip(),
            url=row.get("url", "").strip(),
            date=row.get("date", "").strip(),
            city_hint=row.get("city_hint", "").strip(),
            star_rating=str(row.get("star_rating", "")).strip(),
            text=row.get("text", "").strip(),
            language_hint=row.get("language_hint", "").strip(),
            item_type=row.get("item_type", "").strip(),
            uc_mentioned=raw_uc in {"true", "1", "yes"},
            collection_method=row.get("collection_method", "").strip(),
            collected_at=row.get("collected_at", "").strip(),
        )


@dataclass(slots=True)
class RunLogEntry:
    """Audit log entry for a single collection query or source run."""

    timestamp: str
    source_id: str
    source_name: str
    method: str
    query: str
    items_fetched: int
    items_kept: int
    errors: str = ""

    def to_csv_row(self) -> dict[str, Any]:
        """Serialize entry to a dict matching RUN_LOG_COLUMNS."""
        return asdict(self)


@dataclass(slots=True)
class DropRecord:
    """Record of an item dropped during deduplication."""

    dropped_id: str
    kept_id: str
    source_id: str
    reason: str
    similarity: float
