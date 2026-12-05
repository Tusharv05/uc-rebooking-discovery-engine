"""Reddit official API (PRAW) collector (Sources S03 UC and S09 Non-UC)."""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from dotenv import load_dotenv

from collector.config import CollectorConfig
from collector.models import CorpusItem, RunLogEntry, utc_now_iso
from collector.normalize import normalize_item

logger = logging.getLogger(__name__)


def _build_praw_client(cfg: CollectorConfig) -> Any | None:
    """Create a read-only PRAW Reddit client from environment variables / .env."""
    load_dotenv()
    client_id = os.getenv("REDDIT_CLIENT_ID", "").strip()
    client_secret = os.getenv("REDDIT_CLIENT_SECRET", "").strip()
    user_agent = os.getenv("REDDIT_USER_AGENT", "").strip() or cfg.rate_limit.user_agent

    if not client_id or not client_secret:
        return None

    import praw

    return praw.Reddit(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
        check_for_async=False,
    )


def _utc_from_epoch(epoch: float | int | None) -> tuple[str, datetime | None]:
    """Convert Unix epoch seconds to (YYYY-MM-DD, timezone-aware UTC datetime)."""
    if epoch is None:
        return "", None
    try:
        dt = datetime.fromtimestamp(float(epoch), tz=timezone.utc)
        return dt.strftime("%Y-%m-%d"), dt
    except (TypeError, ValueError, OSError):
        return "", None


def _validate_subreddits(
    reddit: Any,
    subreddits: list[str],
    *,
    delay_seconds: float,
    sleep_fn: Callable[[float], None],
) -> tuple[list[str], list[RunLogEntry]]:
    """Verify each subreddit exists and is accessible; skip invalid/private ones."""
    valid: list[str] = []
    logs: list[RunLogEntry] = []

    for idx, name in enumerate(subreddits):
        if idx > 0:
            sleep_fn(delay_seconds)
        try:
            sub = reddit.subreddit(name)
            # Accessing .id triggers a lightweight metadata fetch in PRAW.
            _ = sub.id
            valid.append(name)
        except Exception as exc:  # noqa: BLE001
            msg = f"Subreddit r/{name} is invalid or inaccessible; skipping ({type(exc).__name__})."
            logger.warning(msg)
            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id="S03/S09",
                    source_name="Reddit",
                    method="reddit_praw",
                    query=f"validate:r/{name}",
                    items_fetched=0,
                    items_kept=0,
                    errors=msg,
                )
            )
    return valid, logs


def _extract_submission_and_comments(
    submission: Any,
    *,
    subreddit_name: str,
    source_id: str,
    source_name: str,
    max_comments: int,
    min_text_length: int,
    cutoff_dt: datetime,
) -> tuple[list[CorpusItem], int]:
    """Extract normalized post + up to max_comments top-level comments (no author PII)."""
    items: list[CorpusItem] = []
    raw_fetched = 0

    date_str, parsed_dt = _utc_from_epoch(getattr(submission, "created_utc", None))
    if parsed_dt is not None and parsed_dt < cutoff_dt:
        return [], 0

    raw_fetched += 1
    title = str(getattr(submission, "title", "") or "").strip()
    selftext = str(getattr(submission, "selftext", "") or "").strip()
    if selftext in {"[removed]", "[deleted]"}:
        selftext = ""
    post_text = f"{title}. {selftext}".strip(". ") if selftext else title

    permalink = str(getattr(submission, "permalink", "") or "").strip()
    post_url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else permalink

    post_item = normalize_item(
        source_id=source_id,
        source_name=source_name,
        text=post_text,
        item_type="reddit_post",
        collection_method="reddit_praw",
        url=post_url,
        date=date_str,
        city_hint=subreddit_name,
        star_rating="",
        native_id=f"post_{getattr(submission, 'id', '')}",
        min_text_length=min_text_length,
    )
    if post_item is not None:
        items.append(post_item)

    comments_forest = getattr(submission, "comments", None)
    if comments_forest is None:
        return items, raw_fetched

    replace_more = getattr(comments_forest, "replace_more", None)
    if callable(replace_more):
        replace_more(limit=0)

    count = 0
    for comment in comments_forest:
        if count >= max_comments:
            break
        body = str(getattr(comment, "body", "") or "").strip()
        if not body or body in {"[removed]", "[deleted]"}:
            continue

        raw_fetched += 1
        c_date, c_dt = _utc_from_epoch(getattr(comment, "created_utc", None))
        if c_dt is not None and c_dt < cutoff_dt:
            continue

        c_permalink = str(getattr(comment, "permalink", "") or "").strip()
        c_url = f"https://www.reddit.com{c_permalink}" if c_permalink.startswith("/") else post_url

        c_item = normalize_item(
            source_id=source_id,
            source_name=source_name,
            text=body,
            item_type="reddit_comment",
            collection_method="reddit_praw",
            url=c_url,
            date=c_date or date_str,
            city_hint=subreddit_name,
            star_rating="",
            native_id=f"comment_{getattr(comment, 'id', '')}",
            min_text_length=min_text_length,
        )
        if c_item is not None:
            items.append(c_item)
            count += 1

    return items, raw_fetched


def _collect_query_group(
    reddit: Any,
    *,
    subreddits: list[str],
    queries: list[str],
    source_id: str,
    source_name: str,
    cap: int,
    cfg: CollectorConfig,
    cutoff_dt: datetime,
    sleep_fn: Callable[[float], None],
) -> tuple[list[CorpusItem], list[RunLogEntry]]:
    """Run subreddit x query searches for one Reddit bucket (S03 or S09)."""
    collected: list[CorpusItem] = []
    logs: list[RunLogEntry] = []
    consecutive_failures = 0
    seen_post_ids: set[str] = set()

    for sub_name in subreddits:
        if len(collected) >= cap or consecutive_failures >= cfg.rate_limit.max_consecutive_failures:
            break

        sub = reddit.subreddit(sub_name)
        for query in queries:
            if len(collected) >= cap:
                break
            if consecutive_failures >= cfg.rate_limit.max_consecutive_failures:
                err = (
                    f"Stopped Reddit ({source_id}) after "
                    f"{cfg.rate_limit.max_consecutive_failures} consecutive failures."
                )
                logger.error(err)
                logs.append(
                    RunLogEntry(
                        timestamp=utc_now_iso(),
                        source_id=source_id,
                        source_name=source_name,
                        method="reddit_praw",
                        query=f"r/{sub_name}:{query}",
                        items_fetched=0,
                        items_kept=0,
                        errors=err,
                    )
                )
                break

            sleep_fn(cfg.rate_limit.min_delay_seconds)
            submissions = None
            last_error = ""
            for attempt in range(cfg.rate_limit.max_retries + 1):
                try:
                    submissions = list(
                        sub.search(
                            query,
                            sort="top",
                            time_filter="year",
                            limit=cfg.reddit.posts_per_query,
                        )
                    )
                    consecutive_failures = 0
                    break
                except Exception as exc:  # noqa: BLE001
                    last_error = f"{type(exc).__name__}: {exc}"
                    if attempt < cfg.rate_limit.max_retries:
                        backoff = cfg.rate_limit.backoff_base_seconds * (2**attempt)
                        logger.warning(
                            "Reddit search failed on r/%s '%s' (attempt %d); backing off %.1fs",
                            sub_name,
                            query,
                            attempt + 1,
                            backoff,
                        )
                        sleep_fn(backoff)
                    else:
                        consecutive_failures += 1

            if submissions is None:
                logs.append(
                    RunLogEntry(
                        timestamp=utc_now_iso(),
                        source_id=source_id,
                        source_name=source_name,
                        method="reddit_praw",
                        query=f"r/{sub_name}:{query}",
                        items_fetched=0,
                        items_kept=0,
                        errors=last_error,
                    )
                )
                continue

            query_fetched = 0
            query_kept = 0
            for submission in submissions:
                if len(collected) >= cap:
                    break
                sub_id = str(getattr(submission, "id", ""))
                if sub_id and sub_id in seen_post_ids:
                    continue
                if sub_id:
                    seen_post_ids.add(sub_id)

                sub_items, raw_count = _extract_submission_and_comments(
                    submission,
                    subreddit_name=sub_name,
                    source_id=source_id,
                    source_name=source_name,
                    max_comments=cfg.reddit.max_comments_per_post,
                    min_text_length=cfg.general.min_text_length,
                    cutoff_dt=cutoff_dt,
                )
                query_fetched += raw_count
                remaining = cap - len(collected)
                trimmed = sub_items[:remaining]
                collected.extend(trimmed)
                query_kept += len(trimmed)

            logs.append(
                RunLogEntry(
                    timestamp=utc_now_iso(),
                    source_id=source_id,
                    source_name=source_name,
                    method="reddit_praw",
                    query=f"r/{sub_name}:{query}",
                    items_fetched=query_fetched,
                    items_kept=query_kept,
                )
            )

    return collected, logs


def collect_reddit_discussions(
    cfg: CollectorConfig,
    *,
    mode: str = "all",
    limit: int | None = None,
    reddit_client: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[list[CorpusItem], list[RunLogEntry]]:
    """Collect UC (S03) and non-UC / segment (S09) discussions via official Reddit API."""
    if not cfg.reddit.enabled:
        return [], []

    reddit = reddit_client or _build_praw_client(cfg)
    if reddit is None:
        msg = (
            "Reddit credentials missing (set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET in .env); "
            "skipping Reddit source."
        )
        logger.warning(msg)
        return [], [
            RunLogEntry(
                timestamp=utc_now_iso(),
                source_id="S03/S09",
                source_name="Reddit",
                method="reddit_praw",
                query="auth_check",
                items_fetched=0,
                items_kept=0,
                errors=msg,
            )
        ]

    valid_subs, validation_logs = _validate_subreddits(
        reddit,
        cfg.reddit.subreddits,
        delay_seconds=cfg.rate_limit.min_delay_seconds,
        sleep_fn=sleep_fn,
    )
    all_logs: list[RunLogEntry] = list(validation_logs)
    all_items: list[CorpusItem] = []

    if not valid_subs:
        return [], all_logs

    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=cfg.general.lookback_days)

    if mode in ("uc", "all"):
        uc_cap = limit if limit is not None else cfg.reddit.uc_cap
        uc_items, uc_logs = _collect_query_group(
            reddit,
            subreddits=valid_subs,
            queries=cfg.queries.uc,
            source_id=cfg.reddit.uc_source_id,
            source_name=cfg.reddit.uc_source_name,
            cap=uc_cap,
            cfg=cfg,
            cutoff_dt=cutoff_dt,
            sleep_fn=sleep_fn,
        )
        all_items.extend(uc_items)
        all_logs.extend(uc_logs)

    if mode in ("nonuc", "all"):
        nonuc_cap = limit if limit is not None else cfg.reddit.nonuc_cap
        nonuc_queries = list(cfg.queries.nonuc) + list(cfg.queries.segment)
        nonuc_items, nonuc_logs = _collect_query_group(
            reddit,
            subreddits=valid_subs,
            queries=nonuc_queries,
            source_id=cfg.reddit.nonuc_source_id,
            source_name=cfg.reddit.nonuc_source_name,
            cap=nonuc_cap,
            cfg=cfg,
            cutoff_dt=cutoff_dt,
            sleep_fn=sleep_fn,
        )
        all_items.extend(nonuc_items)
        all_logs.extend(nonuc_logs)

    logger.info("Reddit collector finished: kept %d items across mode='%s'", len(all_items), mode)
    return all_items, all_logs
