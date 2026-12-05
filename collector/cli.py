"""Command-line interface for the Stage 1 Review Collector."""

from __future__ import annotations

import argparse
import logging
from typing import Sequence

from collector.apple import collect_apple_reviews
from collector.config import (
    CollectorConfig,
    is_valid_apple_app_id,
    is_valid_google_play_app_id,
    load_config,
)
from collector.dedupe import append_run_log, deduplicate_items, load_corpus, save_corpus
from collector.google_play import collect_google_play_reviews
from collector.manual import collect_manual_imports
from collector.models import CorpusItem, RunLogEntry
from collector.pdf_extract import collect_pdf_documents
from collector.reddit import collect_reddit_discussions
from collector.report import ensure_compliance_log, write_collection_report

ALL_SOURCES = ("apple", "google_play", "reddit", "manual", "pdf", "youtube")
DEFAULT_SOURCES = ("apple", "google_play", "reddit", "manual", "pdf")


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="python -m collector",
        description="Stage 1 Review Collector for Urban Company 90-day retention discovery.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run selected collection sources.")
    run_parser.add_argument(
        "--sources",
        nargs="+",
        choices=ALL_SOURCES,
        default=list(DEFAULT_SOURCES),
        help="Sources to run (default: apple google_play reddit manual pdf).",
    )
    run_parser.add_argument(
        "--mode",
        choices=("uc", "nonuc", "all"),
        default="all",
        help="Query mode for Reddit (uc, nonuc, or all).",
    )
    run_parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional per-source item cap override.",
    )
    run_parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to config.yaml (default: config.yaml).",
    )
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be fetched without calling any external API.",
    )
    return parser


def print_dry_run_plan(
    cfg: CollectorConfig,
    sources: Sequence[str],
    mode: str,
    limit: int | None,
) -> None:
    """Display the exact collection plan without making any network calls."""
    print("=== DRY RUN PLAN (no API calls will be made) ===")
    print(f"Lookback window: {cfg.general.lookback_days} days")
    print(f"Min delay between requests: {cfg.rate_limit.min_delay_seconds}s")
    print(f"Corpus output: {cfg.general.corpus_path}")

    for src in sources:
        if src == "apple":
            if not cfg.apple.enabled or not is_valid_apple_app_id(cfg.apple.app_id):
                print(f"- [apple] SKIPPED (enabled={cfg.apple.enabled}, app_id='{cfg.apple.app_id}')")
            else:
                cap = limit if limit is not None else cfg.apple.cap
                print(
                    f"- [apple] Fetch up to {cfg.apple.max_pages} pages for app_id={cfg.apple.app_id} "
                    f"(country={cfg.apple.country}, cap={cap}, max_star_band_share={cfg.apple.max_star_band_share:.0%})"
                )
        elif src == "google_play":
            if not cfg.google_play.enabled or not is_valid_google_play_app_id(cfg.google_play.app_id):
                print(
                    f"- [google_play] SKIPPED (enabled={cfg.google_play.enabled}, "
                    f"app_id='{cfg.google_play.app_id}')"
                )
            else:
                cap = limit if limit is not None else cfg.google_play.cap
                print(
                    f"- [google_play] Fetch stratified reviews for app_id={cfg.google_play.app_id} "
                    f"(country={cfg.google_play.country}, lang={cfg.google_play.lang}, cap={cap}, "
                    f"max_star_band_share={cfg.google_play.max_star_band_share:.0%})"
                )
        elif src == "reddit":
            if not cfg.reddit.enabled:
                print("- [reddit] SKIPPED (disabled in config)")
                continue
            queries: list[str] = []
            if mode in ("uc", "all"):
                queries.extend(cfg.queries.uc)
            if mode in ("nonuc", "all"):
                queries.extend(cfg.queries.nonuc)
                queries.extend(cfg.queries.segment)
            print(
                f"- [reddit] mode={mode}, {len(cfg.reddit.subreddits)} subreddits x {len(queries)} queries "
                f"(uc_cap={limit or cfg.reddit.uc_cap}, nonuc_cap={limit or cfg.reddit.nonuc_cap}, "
                f"max_comments={cfg.reddit.max_comments_per_post})"
            )
        elif src == "manual":
            print(f"- [manual] Validate & merge '{cfg.manual.input_path}'")
        elif src == "pdf":
            print(
                f"- [pdf] Extract & chunk (~{cfg.pdf.chunk_words} words) PDFs from '{cfg.pdf.input_dir}'"
            )
        elif src == "youtube":
            print(f"- [youtube] SKIPPED (enabled={cfg.youtube.enabled})")


def run_sources(
    cfg: CollectorConfig,
    sources: Sequence[str],
    *,
    mode: str = "all",
    limit: int | None = None,
) -> tuple[list[CorpusItem], list[RunLogEntry]]:
    """Execute selected collectors, deduplicate against existing corpus, and write outputs."""
    ensure_compliance_log(cfg.general.compliance_log_path)
    existing = load_corpus(cfg.general.corpus_path)
    new_items: list[CorpusItem] = []
    all_logs: list[RunLogEntry] = []

    for src in sources:
        if src == "apple":
            items, logs = collect_apple_reviews(cfg, limit=limit)
        elif src == "google_play":
            items, logs = collect_google_play_reviews(cfg, limit=limit)
        elif src == "reddit":
            items, logs = collect_reddit_discussions(cfg, mode=mode, limit=limit)
        elif src == "manual":
            items, logs = collect_manual_imports(cfg, limit=limit)
        elif src == "pdf":
            items, logs = collect_pdf_documents(cfg, limit=limit)
        elif src == "youtube":
            logging.getLogger(__name__).info("YouTube source is disabled in config; skipping.")
            continue
        else:
            continue
        new_items.extend(items)
        all_logs.extend(logs)

    merged, drops = deduplicate_items(
        new_items,
        existing_items=existing,
        similarity_threshold=cfg.general.near_dedupe_threshold,
    )
    save_corpus(merged, cfg.general.corpus_path)
    if all_logs:
        append_run_log(all_logs, cfg.general.run_log_path)
    write_collection_report(
        merged,
        all_logs,
        cfg.segment_cues,
        cfg.general.report_path,
    )

    print(
        f"Run complete: existing={len(existing)}, fetched_kept={len(new_items)}, "
        f"dedupe_drops={len(drops)}, total_corpus={len(merged)}"
    )
    print(f"Report written to: {cfg.general.report_path}")
    return merged, all_logs


def main(argv: Sequence[str] | None = None) -> int:
    """Run the collector CLI."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = load_config(args.config)

    if args.command == "run":
        if args.dry_run:
            print_dry_run_plan(cfg, args.sources, args.mode, args.limit)
            return 0
        run_sources(cfg, args.sources, mode=args.mode, limit=args.limit)
        return 0

    return 0
