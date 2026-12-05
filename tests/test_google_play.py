"""Offline unit tests for Google Play Store collector (Source S02)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from collector.apple import star_band_for_rating
from collector.config import load_config
from collector.google_play import collect_google_play_reviews


def test_collect_google_play_stratifies_and_strips_pii() -> None:
    cfg = load_config("config.yaml")
    now_dt = datetime.now(timezone.utc)

    def _fake_fetcher(
        app_id: str,
        *,
        lang: str,
        country: str,
        count: int,
        filter_score_with: int,
    ) -> list[dict[str, Any]]:
        # Return heavy skew on 1-star to verify 50% band cap still holds
        n = 12 if filter_score_with == 1 else 2
        return [
            {
                "reviewId": f"gp_{filter_score_with}_{i}",
                "userName": "ShouldNotAppear",
                "content": f"Booked Urban Company AC service in my PG flat ({filter_score_with} star #{i}). Call 9876543210.",
                "score": filter_score_with,
                "at": now_dt,
            }
            for i in range(n)
        ]

    sleeps: list[float] = []
    items, logs = collect_google_play_reviews(
        cfg,
        limit=100,
        fetcher=_fake_fetcher,
        sleep_fn=sleeps.append,
    )

    assert len(logs) == 5
    assert len(items) > 0
    assert all("ShouldNotAppear" not in x.text for x in items)
    assert all("9876543210" not in x.text for x in items)
    assert all(x.source_id == "S02" for x in items)
    assert all(s >= cfg.rate_limit.min_delay_seconds for s in sleeps)

    # Check 50% star band cap
    low = sum(1 for x in items if star_band_for_rating(x.star_rating) == "1-2")
    assert low / len(items) <= 0.50


def test_collect_google_play_stops_after_3_consecutive_failures() -> None:
    cfg = load_config("config.yaml")
    cfg.rate_limit.max_retries = 0
    cfg.rate_limit.max_consecutive_failures = 3

    calls = 0

    def _failing_fetcher(**kwargs: Any) -> list[dict[str, Any]]:
        nonlocal calls
        calls += 1
        raise RuntimeError("HTTP 429 rate limited")

    items, logs = collect_google_play_reviews(
        cfg,
        fetcher=lambda app_id, **kw: _failing_fetcher(**kw),
        sleep_fn=lambda _: None,
    )

    assert items == []
    assert calls == 3
    assert any("consecutive failures" in log.errors.lower() for log in logs)
