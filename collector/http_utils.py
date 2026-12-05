"""Polite HTTP request helper with rate limiting, exponential backoff, and circuit breaker."""

from __future__ import annotations

import logging
import time
from typing import Callable

import requests

from collector.config import RateLimitConfig

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class PoliteClient:
    """HTTP GET wrapper enforcing minimum delay, retry backoff, and failure cap."""

    def __init__(
        self,
        rate_limit: RateLimitConfig,
        *,
        session: requests.Session | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.rate_limit = rate_limit
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", rate_limit.user_agent)
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._last_request_ts: float | None = None
        self.consecutive_failures: int = 0

    @property
    def tripped(self) -> bool:
        """Return True if the consecutive-failure circuit breaker has tripped."""
        return self.consecutive_failures >= self.rate_limit.max_consecutive_failures

    def wait_for_slot(self) -> None:
        """Sleep if needed so consecutive requests are at least min_delay_seconds apart."""
        if self._last_request_ts is not None:
            elapsed = self._clock() - self._last_request_ts
            remaining = self.rate_limit.min_delay_seconds - elapsed
            if remaining > 0:
                self._sleep(remaining)
        self._last_request_ts = self._clock()

    def get_json(self, url: str) -> dict | None:
        """Fetch JSON from url with exponential backoff on 429/5xx.

        Returns parsed JSON dict on success, or None on failure (incrementing
        consecutive_failures). Raises nothing so callers can fail soft.
        """
        if self.tripped:
            logger.warning("Circuit breaker tripped; skipping request to %s", url)
            return None

        for attempt in range(self.rate_limit.max_retries + 1):
            self.wait_for_slot()
            try:
                resp = self.session.get(url, timeout=self.rate_limit.request_timeout_seconds)
            except requests.RequestException as exc:
                logger.warning("Request error on %s (attempt %d): %s", url, attempt + 1, exc)
                if attempt < self.rate_limit.max_retries:
                    backoff = self.rate_limit.backoff_base_seconds * (2**attempt)
                    self._sleep(backoff)
                    continue
                self.consecutive_failures += 1
                return None

            if resp.status_code == 200:
                self.consecutive_failures = 0
                try:
                    return resp.json()
                except ValueError as exc:
                    logger.warning("Invalid JSON from %s: %s", url, exc)
                    self.consecutive_failures += 1
                    return None

            if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < self.rate_limit.max_retries:
                backoff = self.rate_limit.backoff_base_seconds * (2**attempt)
                logger.warning(
                    "HTTP %d on %s; backing off %.1fs (attempt %d/%d)",
                    resp.status_code,
                    url,
                    backoff,
                    attempt + 1,
                    self.rate_limit.max_retries,
                )
                self._sleep(backoff)
                continue

            logger.warning("HTTP %d on %s; giving up on this request.", resp.status_code, url)
            self.consecutive_failures += 1
            return None

        self.consecutive_failures += 1
        return None
