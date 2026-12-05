"""Unit tests for collection_report.md and compliance_log.csv generation."""

from __future__ import annotations

import csv
from pathlib import Path

from collector.models import CorpusItem, RunLogEntry
from collector.report import ensure_compliance_log, write_collection_report


def test_write_collection_report_includes_bias_and_segment_metrics(tmp_path: Path) -> None:
    items = [
        CorpusItem(
            id="1",
            source_id="S02",
            source_name="Google Play Store (India)",
            url="",
            date="2026-06-10",
            city_hint="",
            star_rating="1",
            text="Urban Company plumber cancelled on my PG flatmate.",
            language_hint="en",
            item_type="app_review",
            uc_mentioned=True,
            collection_method="google_play_scraper",
            collected_at="2026-12-01T00:00:00+00:00",
        ),
        CorpusItem(
            id="2",
            source_id="S09",
            source_name="Reddit (Non-UC)",
            url="",
            date="2026-07-02",
            city_hint="bangalore",
            star_rating="",
            text="Moved to a new city for my first job, asked my landlord for a local electrician.",
            language_hint="en",
            item_type="reddit_post",
            uc_mentioned=False,
            collection_method="reddit_praw",
            collected_at="2026-12-01T00:00:00+00:00",
        ),
        CorpusItem(
            id="3",
            source_id="S01",
            source_name="Apple App Store (India)",
            url="",
            date="2026-07-15",
            city_hint="",
            star_rating="5",
            text="Smooth AC cleaning in my rented flat before summer.",
            language_hint="en",
            item_type="app_review",
            uc_mentioned=False,
            collection_method="apple_rss",
            collected_at="2026-12-01T00:00:00+00:00",
        ),
    ]
    logs = [
        RunLogEntry(
            timestamp="2026-12-01T00:00:00+00:00",
            source_id="S01",
            source_name="Apple",
            method="apple_rss",
            query="app_id=",
            items_fetched=0,
            items_kept=0,
            errors="Invalid app_id",
        )
    ]

    report_file = tmp_path / "collection_report.md"
    md = write_collection_report(
        items,
        logs,
        ["PG", "flatmate", "first job", "landlord", "new city"],
        report_file,
    )

    assert report_file.exists()
    assert "1-2 star share (of rated):** 1 (50.0%)" in md
    assert "4-5 star share (of rated):** 1 (50.0%)" in md
    assert "UC mentioned (`uc_mentioned=true`):** 1" in md
    assert "Non-UC (`uc_mentioned=false`):** 2" in md
    assert "2 / 3 (66.7%)" in md
    assert "Invalid app_id" in md


def test_ensure_compliance_log_creates_template_without_overwriting(tmp_path: Path) -> None:
    log_file = tmp_path / "compliance_log.csv"
    created = ensure_compliance_log(log_file)
    assert created is True

    with log_file.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    source_ids = {r["source_id"] for r in rows}
    assert {"S01", "S02", "S03", "S05", "S07", "S09"}.issubset(source_ids)
    assert all(r["terms_checked"] == "" for r in rows)

    # Calling again must not overwrite manual edits
    log_file.write_text("custom_edit\n", encoding="utf-8")
    created_again = ensure_compliance_log(log_file)
    assert created_again is False
    assert log_file.read_text(encoding="utf-8") == "custom_edit\n"
