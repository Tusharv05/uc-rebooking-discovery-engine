"""Offline unit tests for Apple App Store collector (Source S01) and PoliteClient."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from collector.apple import (
    apply_star_band_cap,
    collect_apple_reviews,
    parse_apple_feed_page,
    star_band_for_rating,
)
from collector.config import load_config
from collector.http_utils import PoliteClient
from collector.models import CorpusItem


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, Any] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeSession:
    def __init__(self, responses: list[_FakeResponse]) -> None:
        self._responses = list(responses)
        self.headers: dict[str, str] = {}
        self.calls: list[str] = []

    def get(self, url: str, timeout: int = 15) -> _FakeResponse:
        self.calls.append(url)
        if not self._responses:
            return _FakeResponse(200, {"feed": {}})
        return self._responses.pop(0)


def _make_entry(
    entry_id: str,
    rating: str,
    title: str,
    body: str,
    updated: str = "2026-10-15T10:00:00-07:00",
) -> dict[str, Any]:
    return {
        "id": {"label": entry_id},
        "im:rating": {"label": rating},
        "title": {"label": title},
        "content": {"label": body},
        "updated": {"label": updated},
        "author": {"name": {"label": "PrivateUser123"}, "uri": {"label": "https://private.example"}},
        "link": {"attributes": {"href": f"https://apps.apple.com/in/review/{entry_id}"}},
    }


def test_parse_apple_feed_strips_pii_and_ignores_author_and_unrated() -> None:
    payload = {
        "feed": {
            "entry": [
                # App metadata entry without im:rating -> must be skipped
                {"id": {"label": "app-meta"}, "title": {"label": "Urban Company"}},
                _make_entry(
                    "rev-1",
                    "5",
                    "Great AC service",
                    "Booked for my rented flat in Bangalore. Technician was punctual, call 9876543210.",
                ),
            ]
        }
    }
    items, raw_count = parse_apple_feed_page(
        payload,
        source_id="S01",
        source_name="Apple App Store (India)",
    )
    assert raw_count == 1
    assert len(items) == 1
    assert items[0].star_rating == "5"
    assert "9876543210" not in items[0].text
    assert "PrivateUser123" not in items[0].text
    assert items[0].date == "2026-10-15"


def test_apply_star_band_cap_enforces_50_percent_limit() -> None:
    def _item(i: int, rating: str) -> CorpusItem:
        return CorpusItem(
            id=f"id-{i}",
            source_id="S01",
            source_name="Apple",
            url="",
            date="2026-10-01",
            city_hint="",
            star_rating=rating,
            text=f"Sample review text number {i} for rented flat.",
            language_hint="en",
            item_type="app_review",
            uc_mentioned=True,
            collection_method="apple_rss",
            collected_at="2026-12-01T00:00:00+00:00",
        )

    # 80 one-star reviews + 20 five-star reviews -> 1-2 band must not exceed 50% of final kept!
    items = [_item(i, "1") for i in range(80)] + [_item(100 + i, "5") for i in range(20)]
    balanced = apply_star_band_cap(items, cap=100, max_star_band_share=0.50)

    low = sum(1 for x in balanced if star_band_for_rating(x.star_rating) == "1-2")
    high = sum(1 for x in balanced if star_band_for_rating(x.star_rating) == "4-5")
    assert len(balanced) == 40
    assert low == 20
    assert high == 20
    assert low / len(balanced) <= 0.50


def test_collect_apple_reviews_paginates_and_stops_on_empty_page() -> None:
    cfg = load_config("config.yaml")
    cfg.apple.app_id = "1032480595"
    cfg.apple.max_pages = 5

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    page1 = _FakeResponse(
        200,
        {
            "feed": {
                "entry": [
                    _make_entry("r1", "1", "Delayed", "Urban Company plumber cancelled last minute in PG.", now_iso),
                    _make_entry("r2", "5", "Smooth", "Booked Urban Company deep cleaning for my shared flat.", now_iso),
                ]
            }
        },
    )
    page2 = _FakeResponse(200, {"feed": {"entry": []}})

    session = _FakeSession([page1, page2])
    sleeps: list[float] = []
    client = PoliteClient(cfg.rate_limit, session=session, sleep_fn=sleeps.append, clock_fn=lambda: 0.0)

    items, logs = collect_apple_reviews(cfg, client=client)
    assert len(items) == 2
    assert len(session.calls) == 2
    assert len(logs) == 2
    assert sleeps == [cfg.rate_limit.min_delay_seconds]


def test_polite_client_backs_off_on_429_and_trips_after_3_failures() -> None:
    cfg = load_config("config.yaml")
    cfg.rate_limit.max_retries = 1
    cfg.rate_limit.max_consecutive_failures = 3

    # 3 consecutive failing requests (each with 1 retry = 2 responses each -> 6 total 429s)
    session = _FakeSession([_FakeResponse(429) for _ in range(6)])
    sleeps: list[float] = []
    client = PoliteClient(cfg.rate_limit, session=session, sleep_fn=sleeps.append, clock_fn=lambda: 100.0)

    for i in range(4):
        result = client.get_json(f"https://example.com/page/{i}")
        assert result is None

    # 4th call must be blocked by the circuit breaker without hitting session.get
    assert client.tripped is True
    assert len(session.calls) == 6
    assert cfg.rate_limit.backoff_base_seconds in sleeps
