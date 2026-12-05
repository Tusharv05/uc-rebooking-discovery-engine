"""Apple App Store public customer-reviews collector (Source S01)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from collector.config import CollectorConfig, is_valid_apple_app_id
from collector.http_utils import PoliteClient
from collector.models import CorpusItem, RunLogEntry, utc_now_iso
from collector.normalize import normalize_item

logger = logging.getLogger(__name__)

_APPLE_RSS_URL = (
    "https://itunes.apple.com/{country}/rss/customerreviews/"
    "page={page}/id={app_id}/sortby=mostrecent/json"
)


def star_band_for_rating(star_rating: str) -> str:
    """Map a 1-5 star rating string to a reporting band: '1-2', '3', or '4-5'."""
    try:
        rating = int(float(star_rating))
    except (TypeError, ValueError):
        return "unknown"
    if rating in (1, 2):
        return "1-2"
    if rating == 3:
        return "3"
    if rating in (4, 5):
        return "4-5"
    return "unknown"


def apply_star_band_cap(
    items: list[CorpusItem],
    *,
    cap: int,
    max_star_band_share: float = 0.50,
) -> list[CorpusItem]:
    """Limit items so total <= cap and no single star band exceeds max_star_band_share."""
    if not items or cap <= 0:
        return []

    bands: dict[str, list[CorpusItem]] = {"1-2": [], "3": [], "4-5": []}
    other: list[CorpusItem] = []
    for item in items:
        band = star_band_for_rating(item.star_rating)
        if band in bands:
            bands[band].append(item)
        else:
            other.append(item)

    max_per_band = max(1, int(cap * max_star_band_share))
    trimmed: dict[str, list[CorpusItem]] = {
        band: bucket[:max_per_band] for band, bucket in bands.items()
    }

    # Ensure no single band exceeds max_star_band_share of the *actual* kept total.
    if max_star_band_share < 1.0:
        ratio_limit = max_star_band_share / (1.0 - max_star_band_share)
        for band in ("1-2", "3", "4-5"):
            other_count = sum(len(trimmed[b]) for b in ("1-2", "3", "4-5") if b != band)
            if other_count == 0:
                if trimmed[band]:
                    logger.warning(
                        "Apple reviews only contain star band '%s'; cannot balance against other bands.",
                        band,
                    )
                continue
            allowed = int(other_count * ratio_limit)
            if len(trimmed[band]) > allowed:
                trimmed[band] = trimmed[band][:allowed]

    # Interleave across bands so trimming to `cap` preserves balance.
    balanced: list[CorpusItem] = []
    indices = {band: 0 for band in ("1-2", "3", "4-5")}
    while len(balanced) < cap:
        progressed = False
        for band in ("1-2", "3", "4-5"):
            idx = indices[band]
            if idx < len(trimmed[band]) and len(balanced) < cap:
                balanced.append(trimmed[band][idx])
                indices[band] += 1
                progressed = True
        if not progressed:
            break

    if len(balanced) < cap and other:
        balanced.extend(other[: cap - len(balanced)])

    return balanced


def _extract_label(obj: Any) -> str:
    """Safely extract Apple RSS JSON {'label': '...'} values."""
    if isinstance(obj, dict):
        return str(obj.get("label", "")).strip()
    return ""


def _extract_link(entry: dict[str, Any]) -> str:
    """Safely extract the review link URL from an Apple RSS entry."""
    link = entry.get("link")
    if isinstance(link, dict):
        attrs = link.get("attributes")
        if isinstance(attrs, dict):
            return str(attrs.get("href", "")).strip()
    if isinstance(link, list):
        for item in link:
            if isinstance(item, dict):
                attrs = item.get("attributes")
                if isinstance(attrs, dict) and attrs.get("href"):
                    return str(attrs["href"]).strip()
    return ""


def _parse_iso_date(raw_date: str) -> tuple[str, datetime | None]:
    """Parse Apple RSS timestamp into YYYY-MM-DD and timezone-aware datetime."""
    if not raw_date:
        return "", None
    try:
        dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.strftime("%Y-%m-%d"), dt
    except ValueError:
        return raw_date[:10], None


def parse_apple_feed_page(
    payload: dict[str, Any],
    *,
    source_id: str,
    source_name: str,
    min_text_length: int = 20,
    cutoff_dt: datetime | None = None,
) -> tuple[list[CorpusItem], int]:
    """Parse one Apple RSS JSON page into normalized CorpusItems.

    Never stores author names or profile URIs. Skips entries without a valid rating.
    Returns (kept_items, raw_entry_count).
    """
    feed = payload.get("feed")
    if not isinstance(feed, dict):
        return [], 0

    entries = feed.get("entry")
    if not entries:
        return [], 0
    if isinstance(entries, dict):
        entries = [entries]

    items: list[CorpusItem] = []
    raw_count = 0

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        # The first entry on page 1 is often app metadata (no im:rating).
        rating_str = _extract_label(entry.get("im:rating"))
        if not rating_str or rating_str not in {"1", "2", "3", "4", "5"}:
            continue

        raw_count += 1
        title = _extract_label(entry.get("title"))
        body = _extract_label(entry.get("content"))
        combined_text = f"{title}. {body}".strip(". ") if title else body

        date_str, parsed_dt = _parse_iso_date(_extract_label(entry.get("updated")))
        if cutoff_dt is not None and parsed_dt is not None and parsed_dt < cutoff_dt:
            continue

        native_id = _extract_label(entry.get("id")) or None
        url = _extract_link(entry)

        item = normalize_item(
            source_id=source_id,
            source_name=source_name,
            text=combined_text,
            item_type="app_review",
            collection_method="apple_rss",
            url=url,
            date=date_str,
            city_hint="",
            star_rating=rating_str,
            native_id=native_id,
            min_text_length=min_text_length,
        )
        if item is not None:
            items.append(item)

    return items, raw_count


def collect_apple_reviews(
    cfg: CollectorConfig,
    *,
    limit: int | None = None,
    client: PoliteClient | None = None,
) -> tuple[list[CorpusItem], list[RunLogEntry]]:
    """Collect reviews from Apple's public India App Store RSS feed (pages 1-10)."""
    apple_cfg = cfg.apple
    logs: list[RunLogEntry] = []

    if not apple_cfg.enabled:
        return [], logs

    if not is_valid_apple_app_id(apple_cfg.app_id):
        msg = f"Invalid or missing Apple app_id '{apple_cfg.app_id}'; skipping Apple source."
        logger.warning(msg)
        logs.append(
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id=apple_cfg.source_id,
                source_name=apple_cfg.source_name,
                method="apple_rss",
                query=f"app_id={apple_cfg.app_id}",
                items_fetched=0,
                items_kept=0,
                errors=msg,
            )
        )
        return [], logs

    http = client or PoliteClient(cfg.rate_limit)
    cap = limit if limit is not None else apple_cfg.cap
    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=cfg.general.lookback_days)

    collected: list[CorpusItem] = []
    max_pages = min(max(1, apple_cfg.max_pages), 10)

    for page in range(1, max_pages + 1):
        if http.tripped:
            err = f"Stopped Apple collector after {cfg.rate_limit.max_consecutive_failures} consecutive failures."
            logger.error(err)
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=apple_cfg.source_id,
                    source_name=apple_cfg.source_name,
                    method="apple_rss",
                    query=f"app_id={apple_cfg.app_id}&page={page}",
                    items_fetched=0,
                    items_kept=0,
                    errors=err,
                )
            )
            break

        url = _APPLE_RSS_URL.format(
            country=apple_cfg.country,
            page=page,
            app_id=apple_cfg.app_id,
        )
        payload = http.get_json(url)
        if payload is None:
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=apple_cfg.source_id,
                    source_name=apple_cfg.source_name,
                    method="apple_rss",
                    query=f"app_id={apple_cfg.app_id}&page={page}",
                    items_fetched=0,
                    items_kept=0,
                    errors="Request failed or returned invalid JSON",
                )
            )
            continue

        page_items, raw_count = parse_apple_feed_page(
            payload,
            source_id=apple_cfg.source_id,
            source_name=apple_cfg.source_name,
            min_text_length=cfg.general.min_text_length,
            cutoff_dt=cutoff_dt,
        )
        logs.append(
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id=apple_cfg.source_id,
                source_name=apple_cfg.source_name,
                method="apple_rss",
                query=f"app_id={apple_cfg.app_id}&page={page}",
                items_fetched=raw_count,
                items_kept=len(page_items),
            )
        )

        if raw_count == 0:
            logger.info("Apple feed page %d returned no review entries; stopping.", page)
            break

        collected.extend(page_items)

    balanced = apply_star_band_cap(
        collected,
        cap=cap,
        max_star_band_share=apple_cfg.max_star_band_share,
    )
    logger.info(
        "Apple collector finished: %d raw valid items -> %d balanced items (cap=%d)",
        len(collected),
        len(balanced),
        cap,
    )
    return balanced, logs
