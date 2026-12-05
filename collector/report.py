"""Collection quality/bias report generator and compliance_log.csv template writer."""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path
from typing import Iterable, Sequence

from collector.apple import star_band_for_rating
from collector.models import (
    COMPLIANCE_LOG_COLUMNS,
    CorpusItem,
    RunLogEntry,
    utc_now_iso,
)

DEFAULT_COMPLIANCE_ROWS: tuple[dict[str, str], ...] = (
    {
        "source_id": "S01",
        "source_name": "Apple App Store (India)",
        "method": "Public customer-reviews RSS JSON feed (pages 1-10)",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Public unauthenticated Apple RSS feed; polite >=1.5s delay.",
        "decision": "use",
        "reason": "Public feed; no login required; stratified by star band.",
    },
    {
        "source_id": "S02",
        "source_name": "Google Play Store (India)",
        "method": "google-play-scraper (stratified 1-5 stars) / manual_import.csv fallback",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Unofficial library fetches public non-logged-in reviews; log ToS risk and keep manual fallback.",
        "decision": "use",
        "reason": "Primary Android review signal in India; stratified to counter negativity bias.",
    },
    {
        "source_id": "S03",
        "source_name": "Reddit (UC-related queries)",
        "method": "Official Reddit API via PRAW (read-only script app)",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Official OAuth script app; respects rate limits; no usernames stored.",
        "decision": "use",
        "reason": "Rich organic discussions from young professionals in Indian metro subreddits.",
    },
    {
        "source_id": "S09",
        "source_name": "Reddit (Non-UC silent-non-returner proxy)",
        "method": "Official Reddit API via PRAW (read-only script app)",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Official OAuth script app; non-UC & segment-led queries.",
        "decision": "use",
        "reason": "Counters silent-non-returner bias by capturing alternatives outside UC.",
    },
    {
        "source_id": "S04",
        "source_name": "YouTube Comments",
        "method": "YouTube Data API v3 (disabled)",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Disabled per project scope (Google Play + Apple + Reddit prioritized).",
        "decision": "exclude",
        "reason": "Excluded by user preference; can be re-enabled in config.yaml if needed.",
    },
    {
        "source_id": "S05",
        "source_name": "Trustpilot / MouthShut / complaint forums",
        "method": "Manual copy via manual_import.csv only",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Site terms restrict automated scraping; no scraper implemented.",
        "decision": "manual only",
        "reason": "Permitted manual sampling (50-100 items) without violating ToS.",
    },
    {
        "source_id": "S06",
        "source_name": "UC public locality pages (no login)",
        "method": "Manual copy via manual_import.csv only",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Never access logged-in UC pages or app endpoints.",
        "decision": "manual only",
        "reason": "Strict compliance with no-UC-scraping constraint.",
    },
    {
        "source_id": "S07",
        "source_name": "Shareholder letters & earnings transcripts",
        "method": "Download public investor PDFs, extract locally via PyMuPDF",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Publicly released investor-relations documents only.",
        "decision": "use",
        "reason": "Grounds repeat-rate context and category mix in official disclosures.",
    },
    {
        "source_id": "S08",
        "source_name": "News articles citing consumer behaviour",
        "method": "Manual copy via manual_import.csv only",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Public news snippets entered manually.",
        "decision": "manual only",
        "reason": "Supplementary context on Indian home-services adoption.",
    },
    {
        "source_id": "S10",
        "source_name": "Competitor app reviews (optional)",
        "method": "Manual copy via manual_import.csv (optional)",
        "terms_checked": "",
        "date_checked": "",
        "clause_or_note": "Optional benchmark for adjacent home-service apps.",
        "decision": "manual only",
        "reason": "Optional comparison if needed.",
    },
)


def ensure_compliance_log(path: str | Path) -> bool:
    """Create compliance_log.csv template if it does not exist. Never overwrites user edits."""
    csv_path = Path(path)
    if csv_path.exists() and csv_path.stat().st_size > 0:
        return False

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COMPLIANCE_LOG_COLUMNS)
        writer.writeheader()
        for row in DEFAULT_COMPLIANCE_ROWS:
            writer.writerow(row)
    return True


def _format_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    if not rows:
        return "_No data available._\n"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def _count_segment_cues(items: Sequence[CorpusItem], cues: Sequence[str]) -> tuple[dict[str, int], int]:
    """Return (per_cue_counts, total_items_matching_any_cue)."""
    compiled = [(cue, re.compile(rf"\b{re.escape(cue)}\b", re.IGNORECASE)) for cue in cues]
    per_cue: dict[str, int] = {cue: 0 for cue in cues}
    any_match_items = 0

    for item in items:
        matched_any = False
        for cue, pattern in compiled:
            if pattern.search(item.text):
                per_cue[cue] += 1
                matched_any = True
        if matched_any:
            any_match_items += 1

    return per_cue, any_match_items


def build_collection_report(
    items: Sequence[CorpusItem],
    run_logs: Iterable[RunLogEntry],
    segment_cues: Sequence[str],
) -> str:
    """Render collection_report.md summarizing volume, bias checks, segment cues, and errors."""
    total = len(items)
    logs_list = list(run_logs)

    by_source = Counter(f"{i.source_id} ({i.source_name})" for i in items)
    by_type = Counter(i.item_type or "unknown" for i in items)
    by_band = Counter(
        star_band_for_rating(i.star_rating) if i.star_rating else "unrated" for i in items
    )
    by_month = Counter(i.date[:7] if len(i.date) >= 7 else "unknown" for i in items)

    uc_true = sum(1 for i in items if i.uc_mentioned)
    uc_false = total - uc_true

    rated_total = by_band["1-2"] + by_band["3"] + by_band["4-5"]
    low_pct = (by_band["1-2"] / rated_total * 100.0) if rated_total else 0.0
    high_pct = (by_band["4-5"] / rated_total * 100.0) if rated_total else 0.0

    cue_counts, any_cue_items = _count_segment_cues(items, segment_cues)
    any_cue_pct = (any_cue_items / total * 100.0) if total else 0.0

    failures = [entry for entry in logs_list if entry.errors.strip()]

    lines: list[str] = [
        "# Stage 1 Collection Report",
        "",
        f"Generated at: `{utc_now_iso()}`  ",
        f"Total unique items in `corpus.csv`: **{total}**",
        "",
        "## 1. Bias Checks (Negativity & Silent Non-Returners)",
        "",
        f"- **Rated items:** {rated_total} / {total}",
        f"- **1-2 star share (of rated):** {by_band['1-2']} ({low_pct:.1f}%)",
        f"- **4-5 star share (of rated):** {by_band['4-5']} ({high_pct:.1f}%)",
        f"- **UC mentioned (`uc_mentioned=true`):** {uc_true} ({(uc_true / total * 100.0) if total else 0.0:.1f}%)",
        f"- **Non-UC (`uc_mentioned=false`):** {uc_false} ({(uc_false / total * 100.0) if total else 0.0:.1f}%)",
        "",
        "## 2. Items per Source",
        "",
        _format_table(
            ("Source", "Count"),
            [(src, str(cnt)) for src, cnt in by_source.most_common()],
        ),
        "## 3. Items per Item Type",
        "",
        _format_table(
            ("Item Type", "Count"),
            [(t, str(cnt)) for t, cnt in by_type.most_common()],
        ),
        "## 4. Items per Star Band",
        "",
        _format_table(
            ("Star Band", "Count"),
            [(band, str(by_band.get(band, 0))) for band in ("1-2", "3", "4-5", "unrated")],
        ),
        "## 5. Items per Month",
        "",
        _format_table(
            ("Month", "Count"),
            [(m, str(cnt)) for m, cnt in sorted(by_month.items(), reverse=True)],
        ),
        "## 6. Young Working Professional / Student Segment Cues (Rough Pre-Check)",
        "",
        f"Items matching at least one segment cue: **{any_cue_items} / {total} ({any_cue_pct:.1f}%)**  ",
        "_Note: Keyword counts are only a rough pre-check; true segment coding happens in Stage 2 LLM extraction._",
        "",
        _format_table(
            ("Cue Keyword", "Matching Items"),
            [(cue, str(cnt)) for cue, cnt in sorted(cue_counts.items(), key=lambda x: (-x[1], x[0]))],
        ),
        "## 7. Failures & Skipped Sources",
        "",
        _format_table(
            ("Source", "Query", "Error / Note"),
            [(f.source_id, f.query, f.errors) for f in failures],
        ),
    ]
    return "\n".join(lines)


def write_collection_report(
    items: Sequence[CorpusItem],
    run_logs: Iterable[RunLogEntry],
    segment_cues: Sequence[str],
    path: str | Path,
) -> str:
    """Build and write collection_report.md to disk, returning the Markdown text."""
    report_md = build_collection_report(items, run_logs, segment_cues)
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report_md, encoding="utf-8")
    return report_md
