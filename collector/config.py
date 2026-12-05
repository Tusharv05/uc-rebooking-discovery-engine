"""Configuration loading and validation for the collector package."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

_SUBREDDIT_RE = re.compile(r"^[A-Za-z0-9_]{2,21}$")
_APPLE_APP_ID_RE = re.compile(r"^\d{6,15}$")
_GOOGLE_PLAY_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
_MIN_ALLOWED_DELAY_SECONDS = 1.5


@dataclass
class GeneralConfig:
    """General pipeline settings."""

    lookback_days: int = 365
    min_text_length: int = 20
    near_dedupe_threshold: float = 0.90
    corpus_path: str = "corpus.csv"
    run_log_path: str = "run_log.csv"
    report_path: str = "collection_report.md"
    compliance_log_path: str = "compliance_log.csv"


@dataclass
class RateLimitConfig:
    """Politeness, retry, and circuit-breaker settings."""

    min_delay_seconds: float = 1.5
    max_retries: int = 3
    backoff_base_seconds: float = 2.0
    max_consecutive_failures: int = 3
    request_timeout_seconds: int = 15
    user_agent: str = "DiscoveryEngineCollector/1.0 (public-research; non-commercial)"


@dataclass
class AppleSourceConfig:
    """Apple App Store public customer-reviews feed settings."""

    enabled: bool = True
    source_id: str = "S01"
    source_name: str = "Apple App Store (India)"
    app_id: str = ""
    country: str = "in"
    max_pages: int = 10
    cap: int = 500
    max_star_band_share: float = 0.50


@dataclass
class RedditSourceConfig:
    """Reddit official API (PRAW) settings."""

    enabled: bool = True
    uc_source_id: str = "S03"
    uc_source_name: str = "Reddit (UC-related)"
    nonuc_source_id: str = "S09"
    nonuc_source_name: str = "Reddit (Non-UC silent-non-returner proxy)"
    uc_cap: int = 300
    nonuc_cap: int = 150
    posts_per_query: int = 10
    max_comments_per_post: int = 40
    subreddits: list[str] = field(default_factory=list)


@dataclass
class GooglePlaySourceConfig:
    """Google Play Store reviews settings (S02)."""

    enabled: bool = True
    source_id: str = "S02"
    source_name: str = "Google Play Store (India)"
    app_id: str = "com.urbanclap.urbanclap"
    country: str = "in"
    lang: str = "en"
    cap: int = 450
    max_star_band_share: float = 0.50


@dataclass
class YouTubeSourceConfig:
    """YouTube Data API v3 settings (optional, disabled by default)."""

    enabled: bool = False
    source_id: str = "S04"
    source_name: str = "YouTube Comments"
    cap: int = 250
    max_comments_per_video: int = 500
    video_ids: list[str] = field(default_factory=list)


@dataclass
class ManualSourceConfig:
    """Manual CSV import settings."""

    enabled: bool = True
    input_path: str = "manual_import.csv"


@dataclass
class PdfSourceConfig:
    """Local PDF extraction settings."""

    enabled: bool = True
    source_id: str = "S07"
    source_name: str = "Public Investor Docs & Transcripts"
    input_dir: str = "data/pdfs"
    chunk_words: int = 500


@dataclass
class QueriesConfig:
    """Query lists for UC, non-UC, and segment-led discovery."""

    uc: list[str] = field(default_factory=list)
    nonuc: list[str] = field(default_factory=list)
    segment: list[str] = field(default_factory=list)


@dataclass
class CollectorConfig:
    """Root configuration object loaded from config.yaml."""

    general: GeneralConfig
    rate_limit: RateLimitConfig
    apple: AppleSourceConfig
    google_play: GooglePlaySourceConfig
    reddit: RedditSourceConfig
    youtube: YouTubeSourceConfig
    manual: ManualSourceConfig
    pdf: PdfSourceConfig
    queries: QueriesConfig
    segment_cues: list[str] = field(default_factory=list)


def is_valid_apple_app_id(app_id: str) -> bool:
    """Return True if app_id looks like a valid numeric Apple App Store ID."""
    return bool(_APPLE_APP_ID_RE.match(str(app_id).strip()))


def is_valid_google_play_app_id(app_id: str) -> bool:
    """Return True if app_id looks like a valid Android package ID (e.g. com.example.app)."""
    return bool(_GOOGLE_PLAY_ID_RE.match(str(app_id).strip()))


def is_valid_subreddit_name(name: str) -> bool:
    """Return True if name matches Reddit's subreddit naming rules."""
    cleaned = str(name).strip().removeprefix("r/").removeprefix("/r/")
    return bool(_SUBREDDIT_RE.match(cleaned))


def sanitize_subreddits(subreddits: list[str]) -> tuple[list[str], list[str]]:
    """Split subreddits into (valid_cleaned_names, invalid_names)."""
    valid: list[str] = []
    invalid: list[str] = []
    seen: set[str] = set()
    for raw in subreddits:
        cleaned = str(raw).strip().removeprefix("r/").removeprefix("/r/")
        if not is_valid_subreddit_name(cleaned):
            invalid.append(str(raw))
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            valid.append(cleaned)
    return valid, invalid


def validate_config(cfg: CollectorConfig) -> list[str]:
    """Validate config invariants and return a list of warning messages."""
    warnings: list[str] = []

    if cfg.rate_limit.min_delay_seconds < _MIN_ALLOWED_DELAY_SECONDS:
        warnings.append(
            f"rate_limit.min_delay_seconds ({cfg.rate_limit.min_delay_seconds}) "
            f"is below {_MIN_ALLOWED_DELAY_SECONDS}s; enforcing {_MIN_ALLOWED_DELAY_SECONDS}s."
        )
        cfg.rate_limit.min_delay_seconds = _MIN_ALLOWED_DELAY_SECONDS

    if cfg.apple.enabled and not is_valid_apple_app_id(cfg.apple.app_id):
        warnings.append(
            f"Apple app_id '{cfg.apple.app_id}' is missing or invalid; "
            "Apple source will be skipped until a valid numeric App Store ID is set."
        )

    if cfg.google_play.enabled and not is_valid_google_play_app_id(cfg.google_play.app_id):
        warnings.append(
            f"Google Play app_id '{cfg.google_play.app_id}' is missing or invalid; "
            "Google Play source will be skipped until a valid Android package ID is set."
        )

    valid_subs, invalid_subs = sanitize_subreddits(cfg.reddit.subreddits)
    for bad in invalid_subs:
        warnings.append(f"Invalid subreddit name '{bad}' skipped during config validation.")
    cfg.reddit.subreddits = valid_subs

    if not (0.0 < cfg.general.near_dedupe_threshold <= 1.0):
        raise ValueError("general.near_dedupe_threshold must be in (0.0, 1.0].")

    if not (0.0 < cfg.apple.max_star_band_share <= 1.0):
        raise ValueError("sources.apple.max_star_band_share must be in (0.0, 1.0].")

    if not (0.0 < cfg.google_play.max_star_band_share <= 1.0):
        raise ValueError("sources.google_play.max_star_band_share must be in (0.0, 1.0].")

    for msg in warnings:
        logger.warning(msg)

    return warnings


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    val = data.get(key)
    return val if isinstance(val, dict) else {}


def load_config(path: str | Path = "config.yaml") -> CollectorConfig:
    """Load, parse, and validate collector configuration from a YAML file."""
    cfg_path = Path(path)
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config file not found: {cfg_path}")

    with cfg_path.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    sources = _section(raw, "sources")
    cfg = CollectorConfig(
        general=GeneralConfig(**_section(raw, "general")),
        rate_limit=RateLimitConfig(**_section(raw, "rate_limit")),
        apple=AppleSourceConfig(**_section(sources, "apple")),
        google_play=GooglePlaySourceConfig(**_section(sources, "google_play")),
        reddit=RedditSourceConfig(**_section(sources, "reddit")),
        youtube=YouTubeSourceConfig(**_section(sources, "youtube")),
        manual=ManualSourceConfig(**_section(sources, "manual")),
        pdf=PdfSourceConfig(**_section(sources, "pdf")),
        queries=QueriesConfig(**_section(raw, "queries")),
        segment_cues=list(raw.get("segment_cues") or []),
    )
    validate_config(cfg)
    return cfg
