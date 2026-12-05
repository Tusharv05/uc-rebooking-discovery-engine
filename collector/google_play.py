"""Google Play Store reviews collector (Source S02).

Uses the optional `google-play-scraper` library to pull public, non-logged-in
reviews stratified across star ratings 1-5 (India store). ToS risk is documented
in `compliance_log.csv`; manual stratified sampling via `manual_import.csv`
remains the built-in fallback if the library is unavailable or blocked.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from collector.apple import apply_star_band_cap
from collector.config import CollectorConfig, is_valid_google_play_app_id
from collector.models import CorpusItem, RunLogEntry, utc_now_iso
from collector.normalize import normalize_item

logger = logging.getLogger(__name__)


def _default_play_fetcher(
    app_id: str,
    *,
    lang: str,
    country: str,
    count: int,
    filter_score_with: int,
) -> list[dict[str, Any]]:
    """Fetch public Google Play reviews for a single star rating via google-play-scraper."""
    gps = importlib.import_module("google_play_scraper")
    result, _token = gps.reviews(
        app_id,
        lang=lang,
        country=country,
        sort=gps.Sort.NEWEST,
        count=count,
        filter_score_with=filter_score_with,
    )
    return list(result or [])


def _parse_play_date(raw_at: Any) -> tuple[str, datetime | None]:
    """Convert google-play-scraper `at` datetime/string to (YYYY-MM-DD, aware datetime)."""
    if isinstance(raw_at, datetime):
        dt = raw_at if raw_at.tzinfo is not None else raw_at.replace(tzinfo=timezone.utc)
        return dt.strftime("%Y-%m-%d"), dt
    if isinstance(raw_at, str) and raw_at.strip():
        try:
            dt = datetime.fromisoformat(raw_at.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%d"), dt
        except ValueError:
            return raw_at.strip()[:10], None
    return "", None


def collect_google_play_reviews(
    cfg: CollectorConfig,
    *,
    limit: int | None = None,
    fetcher: Callable[..., list[dict[str, Any]]] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[list[CorpusItem], list[RunLogEntry]]:
    """Collect stratified Google Play Store reviews across ratings 1-5 (no PII)."""
    gp_cfg = cfg.google_play
    logs: list[RunLogEntry] = []

    if not gp_cfg.enabled:
        return [], logs

    if not is_valid_google_play_app_id(gp_cfg.app_id):
        msg = f"Invalid Google Play app_id '{gp_cfg.app_id}'; skipping Google Play source."
        logger.warning(msg)
        logs.append(
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id=gp_cfg.source_id,
                source_name=gp_cfg.source_name,
                method="google_play_scraper",
                query=f"app_id={gp_cfg.app_id}",
                items_fetched=0,
                items_kept=0,
                errors=msg,
            )
        )
        return [], logs

    if fetcher is None:
        if importlib.util.find_spec("google_play_scraper") is None:
            msg = (
                "Optional package 'google-play-scraper' is not installed. "
                "Install it with `pip install google-play-scraper` or import S02 via manual_import.csv."
            )
            logger.warning(msg)
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=gp_cfg.source_id,
                    source_name=gp_cfg.source_name,
                    method="google_play_scraper",
                    query=f"app_id={gp_cfg.app_id}",
                    items_fetched=0,
                    items_kept=0,
                    errors=msg,
                )
            )
            return [], logs
        fetch_fn = _default_play_fetcher
    else:
        fetch_fn = fetcher

    cap = limit if limit is not None else gp_cfg.cap
    per_star_count = max(20, int(cap / 3))
    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=cfg.general.lookback_days)
    app_url = f"https://play.google.com/store/apps/details?id={gp_cfg.app_id}"

    collected: list[CorpusItem] = []
    consecutive_failures = 0

    for idx, star in enumerate((1, 2, 3, 4, 5)):
        if consecutive_failures >= cfg.rate_limit.max_consecutive_failures:
            err = (
                f"Stopped Google Play collector after "
                f"{cfg.rate_limit.max_consecutive_failures} consecutive failures."
            )
            logger.error(err)
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=gp_cfg.source_id,
                    source_name=gp_cfg.source_name,
                    method="google_play_scraper",
                    query=f"app_id={gp_cfg.app_id}&star={star}",
                    items_fetched=0,
                    items_kept=0,
                    errors=err,
                )
            )
            break

        if idx > 0:
            sleep_fn(cfg.rate_limit.min_delay_seconds)

        raw_reviews: list[dict[str, Any]] | None = None
        last_error = ""
        for attempt in range(cfg.rate_limit.max_retries + 1):
            try:
                raw_reviews = fetch_fn(
                    gp_cfg.app_id,
                    lang=gp_cfg.lang,
                    country=gp_cfg.country,
                    count=per_star_count,
                    filter_score_with=star,
                )
                consecutive_failures = 0
                break
            except Exception as exc:  # noqa: BLE001
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt < cfg.rate_limit.max_retries:
                    backoff = cfg.rate_limit.backoff_base_seconds * (2**attempt)
                    logger.warning(
                        "Google Play fetch failed for star=%d (attempt %d); backing off %.1fs",
                        star,
                        attempt + 1,
                        backoff,
                    )
                    sleep_fn(backoff)
                else:
                    consecutive_failures += 1

        if raw_reviews is None:
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=gp_cfg.source_id,
                    source_name=gp_cfg.source_name,
                    method="google_play_scraper",
                    query=f"app_id={gp_cfg.app_id}&star={star}",
                    items_fetched=0,
                    items_kept=0,
                    errors=last_error,
                )
            )
            continue

        kept_for_star = 0
        for row in raw_reviews:
            if not isinstance(row, dict):
                continue
            text = str(row.get("content") or "").strip()
            score = row.get("score", star)
            date_str, parsed_dt = _parse_play_date(row.get("at"))
            if parsed_dt is not None and parsed_dt < cutoff_dt:
                continue

            native_id = str(row.get("reviewId") or "").strip() or None
            # Explicitly ignore userName / userImage to avoid storing PII.
            item = normalize_item(
                source_id=gp_cfg.source_id,
                source_name=gp_cfg.source_name,
                text=text,
                item_type="app_review",
                collection_method="google_play_scraper",
                url=app_url,
                date=date_str,
                city_hint="",
                star_rating=score,
                native_id=native_id,
                min_text_length=cfg.general.min_text_length,
            )
            if item is not None:
                collected.append(item)
                kept_for_star += 1

        logs.append(
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id=gp_cfg.source_id,
                source_name=gp_cfg.source_name,
                method="google_play_scraper",
                query=f"app_id={gp_cfg.app_id}&star={star}",
                items_fetched=len(raw_reviews),
                items_kept=kept_for_star,
            )
        )

    balanced = apply_star_band_cap(
        collected,
        cap=cap,
        max_star_band_share=gp_cfg.max_star_band_share,
    )
    logger.info(
        "Google Play collector finished: %d raw valid items -> %d balanced items (cap=%d)",
        len(collected),
        len(balanced),
        cap,
    )
    return balanced, logs
