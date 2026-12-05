"""Unit tests for configuration loading and validation."""

from pathlib import Path

from collector.config import (
    is_valid_apple_app_id,
    is_valid_google_play_app_id,
    is_valid_subreddit_name,
    load_config,
    sanitize_subreddits,
    validate_config,
)


def test_load_project_config_yaml() -> None:
    cfg = load_config(Path("config.yaml"))
    assert cfg.rate_limit.min_delay_seconds >= 1.5
    assert cfg.rate_limit.max_consecutive_failures == 3
    assert "bangalore" in cfg.reddit.subreddits
    assert len(cfg.queries.uc) >= 10
    assert len(cfg.queries.nonuc) >= 10
    assert len(cfg.queries.segment) >= 4


def test_enforces_minimum_delay() -> None:
    cfg = load_config(Path("config.yaml"))
    cfg.rate_limit.min_delay_seconds = 0.2
    warnings = validate_config(cfg)
    assert cfg.rate_limit.min_delay_seconds == 1.5
    assert any("min_delay_seconds" in w for w in warnings)


def test_validates_apple_id_and_subreddits() -> None:
    assert is_valid_apple_app_id("1032480595") is True
    assert is_valid_apple_app_id("") is False
    assert is_valid_apple_app_id("not-an-id") is False

    assert is_valid_google_play_app_id("com.urbanclap.urbanclap") is True
    assert is_valid_google_play_app_id("invalid") is False

    assert is_valid_subreddit_name("bangalore") is True
    assert is_valid_subreddit_name("r/bangalore") is True
    assert is_valid_subreddit_name("bad subreddit!") is False

    valid, invalid = sanitize_subreddits(["r/bangalore", "bangalore", "bad sub!", "pune"])
    assert valid == ["bangalore", "pune"]
    assert invalid == ["bad sub!"]
