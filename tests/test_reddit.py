"""Offline unit tests for Reddit PRAW collector (Sources S03 & S09)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from collector.config import load_config
from collector.reddit import collect_reddit_discussions


class _FakeComment:
    def __init__(self, cid: str, body: str, created_utc: float, permalink: str) -> None:
        self.id = cid
        self.body = body
        self.created_utc = created_utc
        self.permalink = permalink
        self.author = "should_never_be_stored"


class _FakeCommentForest(list):
    def __init__(self, comments: list[_FakeComment]) -> None:
        super().__init__(comments)
        self.replace_more_called_with: int | None = None

    def replace_more(self, limit: int = 0) -> None:
        self.replace_more_called_with = limit


class _FakeSubmission:
    def __init__(
        self,
        sid: str,
        title: str,
        selftext: str,
        created_utc: float,
        permalink: str,
        comments: list[_FakeComment],
    ) -> None:
        self.id = sid
        self.title = title
        self.selftext = selftext
        self.created_utc = created_utc
        self.permalink = permalink
        self.author = "private_reddit_user"
        self.comments = _FakeCommentForest(comments)


class _FakeSubreddit:
    def __init__(self, name: str, submissions: list[_FakeSubmission], *, fail: bool = False) -> None:
        self._name = name
        self._submissions = submissions
        self._fail = fail

    @property
    def id(self) -> str:
        if self._fail:
            raise RuntimeError("Subreddit not found")
        return f"sub_{self._name}"

    def search(self, query: str, sort: str = "top", time_filter: str = "year", limit: int = 10) -> list[Any]:
        if self._fail:
            raise RuntimeError("API error")
        return self._submissions[:limit]


class _FakeReddit:
    def __init__(self, subs: dict[str, _FakeSubreddit]) -> None:
        self._subs = subs

    def subreddit(self, name: str) -> _FakeSubreddit:
        return self._subs[name]


def test_collect_reddit_uc_and_nonuc_modes_and_city_hint() -> None:
    cfg = load_config("config.yaml")
    cfg.reddit.subreddits = ["bangalore", "nonexistent_sub"]
    cfg.queries.uc = ["urban company flat"]
    cfg.queries.nonuc = ["who do you call for AC service"]
    cfg.queries.segment = []

    now_ts = datetime.now(timezone.utc).timestamp()
    submission = _FakeSubmission(
        sid="abc123",
        title="Moved to Bangalore for my first job, need AC service",
        selftext="Should I book Urban Company or ask my broker? Call 9876543210.",
        created_utc=now_ts,
        permalink="/r/bangalore/comments/abc123/moved_to_bangalore/",
        comments=[
            _FakeComment(
                "c1",
                "Local technician near Koramangala is half the price of UC, ask u/localguy.",
                now_ts,
                "/r/bangalore/comments/abc123/moved_to_bangalore/c1/",
            ),
            _FakeComment("c2", "[deleted]", now_ts, "/r/bangalore/comments/abc123/c2/"),
        ],
    )

    fake_reddit = _FakeReddit(
        {
            "bangalore": _FakeSubreddit("bangalore", [submission]),
            "nonexistent_sub": _FakeSubreddit("nonexistent_sub", [], fail=True),
        }
    )

    sleeps: list[float] = []
    items, logs = collect_reddit_discussions(
        cfg,
        mode="all",
        reddit_client=fake_reddit,
        sleep_fn=sleeps.append,
    )

    # Expect post + 1 valid comment for S03 (UC) and post + 1 valid comment for S09 (non-UC)
    assert len(items) == 4
    assert submission.comments.replace_more_called_with == 0
    assert all(i.city_hint == "bangalore" for i in items)
    assert all("9876543210" not in i.text for i in items)
    assert all("u/localguy" not in i.text for i in items)
    assert all("private_reddit_user" not in i.text for i in items)

    source_ids = {i.source_id for i in items}
    assert source_ids == {"S03", "S09"}
    # Invalid subreddit logged and skipped
    assert any("nonexistent_sub" in log.errors for log in logs)
    assert all(s >= cfg.rate_limit.min_delay_seconds for s in sleeps)


def test_collect_reddit_skips_cleanly_when_credentials_missing(monkeypatch) -> None:
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    cfg = load_config("config.yaml")

    items, logs = collect_reddit_discussions(cfg, mode="uc")
    assert items == []
    assert len(logs) == 1
    assert "credentials missing" in logs[0].errors.lower()
