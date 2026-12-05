"""Unit tests for exact and near-duplicate deduplication and corpus I/O."""

from pathlib import Path

from collector.dedupe import deduplicate_items, load_corpus, save_corpus
from collector.models import CorpusItem


def _make_item(
    item_id: str,
    text: str,
    *,
    source_id: str = "S01",
    date: str = "2026-02-01",
) -> CorpusItem:
    return CorpusItem(
        id=item_id,
        source_id=source_id,
        source_name="Test Source",
        url="",
        date=date,
        city_hint="bangalore",
        star_rating="4",
        text=text,
        language_hint="en",
        item_type="app_review",
        uc_mentioned=True,
        collection_method="apple_rss",
        collected_at="2026-03-01T10:00:00+00:00",
    )


def test_exact_id_deduplication() -> None:
    a = _make_item("id1", "Booked deep cleaning before moving into my rented flat.")
    b = _make_item("id1", "Booked deep cleaning before moving into my rented flat.")
    kept, drops = deduplicate_items([a, b])
    assert len(kept) == 1
    assert len(drops) == 1
    assert drops[0].reason == "exact_id"
    assert drops[0].similarity == 1.0


def test_near_duplicate_within_same_source_keeps_earliest() -> None:
    later = _make_item(
        "id_later",
        "Booked Urban Company for AC servicing in my shared flat and the technician was great!",
        date="2026-04-10",
    )
    earlier = _make_item(
        "id_earlier",
        "Booked Urban Company for AC servicing in my shared flat and the technician was great",
        date="2026-01-05",
    )
    kept, drops = deduplicate_items([later, earlier], similarity_threshold=0.90)
    assert len(kept) == 1
    assert kept[0].id == "id_earlier"
    assert len(drops) == 1
    assert drops[0].dropped_id == "id_later"
    assert drops[0].kept_id == "id_earlier"
    assert drops[0].reason == "near_duplicate"
    assert drops[0].similarity > 0.90


def test_near_duplicate_across_different_sources_not_dropped() -> None:
    a = _make_item(
        "id_apple",
        "Used Urban Company for bathroom deep cleaning after shifting to Pune.",
        source_id="S01",
    )
    b = _make_item(
        "id_reddit",
        "Used Urban Company for bathroom deep cleaning after shifting to Pune.",
        source_id="S03",
    )
    kept, drops = deduplicate_items([a, b], similarity_threshold=0.90)
    assert len(kept) == 2
    assert len(drops) == 0


def test_rerun_idempotency_with_existing_corpus(tmp_path: Path) -> None:
    corpus_file = tmp_path / "corpus.csv"
    first_batch = [
        _make_item("id1", "First review about plumber service in Koramangala flat."),
        _make_item("id2", "Second review about deep cleaning for bachelors in Gurgaon."),
    ]
    kept1, _ = deduplicate_items(first_batch)
    save_corpus(kept1, corpus_file)

    loaded = load_corpus(corpus_file)
    assert len(loaded) == 2

    kept2, drops2 = deduplicate_items(first_batch, existing_items=loaded)
    assert len(kept2) == 2
    assert len(drops2) == 2
