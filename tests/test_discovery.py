"""Offline unit tests for PRD v2 Discovery Engine (schema, quote check, Wilson CI, rubric, Ask, skeptic, JSON export)."""

from __future__ import annotations

import csv
from pathlib import Path

from collector.models import CorpusItem
from discovery.analytics import compute_cuts, compute_opportunity_matrix, wilson_ci
from discovery.ask import answer_question, verify_numbers_in_text
from discovery.export_json import export_static_data_bundle
from discovery.extractor import extract_item_baseline, save_extractions
from discovery.golden_set import create_golden_set_template, evaluate_golden_set
from discovery.schema import verify_verbatim_quote
from discovery.skeptic import run_skeptic_pass


def _sample_corpus() -> list[CorpusItem]:
    return [
        CorpusItem(
            id="c1",
            source_id="S01",
            source_name="Apple App Store",
            url="",
            date="2026-10-15",
            city_hint="bangalore",
            star_rating="5",
            text="Booked Urban Company AC service in my shared flat after moving for my first job. Technician was great, totally forgot to rebook later.",
            language_hint="en",
            item_type="app_review",
            uc_mentioned=True,
            collection_method="apple_rss",
            collected_at="2026-12-01T00:00:00+00:00",
        ),
        CorpusItem(
            id="c2",
            source_id="S02",
            source_name="Google Play",
            url="",
            date="2026-11-02",
            city_hint="pune",
            star_rating="1",
            text="Plumber cancelled last minute on a Sunday and customer care never replied. Asked my landlord for a local plumber instead.",
            language_hint="en",
            item_type="app_review",
            uc_mentioned=False,
            collection_method="google_play_scraper",
            collected_at="2026-12-01T00:00:00+00:00",
        ),
        CorpusItem(
            id="c3",
            source_id="S02",
            source_name="Google Play",
            url="",
            date="2026-11-10",
            city_hint="mumbai",
            star_rating="2",
            text="Rates are high and too expensive compared to local options, please add coupons or lower convenience fee.",
            language_hint="en",
            item_type="app_review",
            uc_mentioned=True,
            collection_method="google_play_scraper",
            collected_at="2026-12-01T00:00:00+00:00",
        ),
        CorpusItem(
            id="c4",
            source_id="S07",
            source_name="Public Investor Docs",
            url="UC_Shareholders_Letter_Q2_FY27.pdf#page=4",
            date="",
            city_hint="",
            star_rating="",
            text="Repeat customers accounted for 84% of net transaction value across core categories.",
            language_hint="en",
            item_type="document_chunk",
            uc_mentioned=False,
            collection_method="pdf_extract",
            collected_at="2026-12-01T00:00:00+00:00",
        ),
    ]


def test_v2_baseline_extraction_and_verbatim_quote_check() -> None:
    corpus = _sample_corpus()
    ins1 = extract_item_baseline(corpus[0])
    ins2 = extract_item_baseline(corpus[1])
    ins3 = extract_item_baseline(corpus[2])

    assert ins1.service_category == "ac_appliance"
    assert ins1.segment_fit == "explicit"
    assert ins1.household_type == "shared_flat"
    assert ins1.quote_verified is True

    assert ins2.service_category == "plumbing_electrical"
    assert ins2.outcome == "went_local"
    assert ins2.who_turned_to in {"local_technician", "landlord_broker_society"}

    assert ins3.opportunity_theme == "price_discount_out_of_scope"
    assert verify_verbatim_quote("Booked Urban Company AC service", corpus[0].text) is True
    assert verify_verbatim_quote("This quote was invented by an LLM", corpus[0].text) is False


def test_wilson_ci_and_pxlxaxr_out_of_scope_scoring() -> None:
    lo, hi = wilson_ci(50, 100)
    assert 39.0 < lo < 42.0
    assert 58.0 < hi < 61.0

    insights = [extract_item_baseline(c) for c in _sample_corpus()]
    skeptic = run_skeptic_pass(insights)
    verdicts = {s["theme_id"]: s["verdict"] for s in skeptic}
    matrix = compute_opportunity_matrix(insights, skeptic_verdicts=verdicts)

    oos = next(r for r in matrix if r.theme_id == "price_discount_out_of_scope")
    assert oos.addressable_score == 0
    assert oos.score == 0
    assert oos.skeptic_verdict == "Out of scope"


def test_ask_engine_thin_data_rules_and_number_check() -> None:
    insights = [extract_item_baseline(c) for c in _sample_corpus()]
    ans = answer_question("4. Why did or didn't they book again, in their own words?", insights)
    assert ans.n == 3
    assert ans.anecdotal is True
    assert ans.hide_pct is True  # n < 10 hides percentages
    assert ans.ci_low_pct is None
    assert len(ans.quotes) >= 1

    assert verify_numbers_in_text("Found 3 of 10 items (30%)", {"3", "10", "30"}) is True
    assert verify_numbers_in_text("Found 99 items", {"3", "10"}) is False

    # Off-topic questions must be cleanly refused as unmapped (out of scope)
    for off_topic in (
        "Who won the cricket match?",
        "Why is the sky blue?",
        "When is the next holiday?",
        "Write me a poem about rain",
    ):
        refusal = answer_question(off_topic, insights)
        assert refusal.intent_id == "unmapped"
        assert refusal.n == 0
        assert refusal.bars == []

    # Flexible review query (custom filter: AC reviews on Apple)
    flex = answer_question("What do Apple App Store reviews say about AC service?", insights)
    assert flex.intent_id != "unmapped"
    assert flex.n == 1
    assert "AC & appliance" in flex.headline
    assert "[" not in flex.headline

    # Combined 2-part question
    combo = answer_question(
        "What do customers expect once a booking is complete? And what do they do outside the app?",
        insights,
    )
    assert combo.intent_id == "combined"
    assert len(combo.sub_answers) == 2

    # InstaHelp questions must be explicitly excluded per metric scope
    ih = answer_question("What do reviews say about InstaHelp?", insights)
    assert ih.intent_id == "unmapped"
    assert "InstaHelp" in ih.headline


def test_golden_set_6_fields_and_static_json_bundle(tmp_path: Path) -> None:
    corpus = _sample_corpus()
    insights = [extract_item_baseline(c) for c in corpus]

    gs_path = create_golden_set_template(
        corpus, insights, output_path=tmp_path / "golden_set.csv", sample_size=3, overwrite=True
    )
    with gs_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    rows[0]["human_category"] = rows[0]["engine_category"]
    rows[0]["human_theme"] = "single_category_mental_model"
    rows[0]["rejected_or_corrected"] = "yes"
    rows[0]["human_notes"] = "Corrected theme after reading full context."
    with gs_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    res = evaluate_golden_set(gs_path)
    assert res["labelled_rows"] == 1
    assert res["field_agreement"]["category"]["accuracy_pct"] == 100.0
    assert len(res["corrections"]) == 1

    # Export all 10 PRD Section 5 JSON files
    from collector.dedupe import save_corpus

    corpus_csv = tmp_path / "corpus.csv"
    insights_csv = tmp_path / "extracted_insights.csv"
    save_corpus(corpus, corpus_csv)
    save_extractions(insights, insights_csv)

    written = export_static_data_bundle(
        corpus_path=corpus_csv,
        insights_path=insights_csv,
        compliance_path="compliance_log.csv",
        golden_set_path=gs_path,
        out_dir=tmp_path / "data",
    )
    assert len(written) == 10
    assert all(p.exists() for p in written.values())
    assert "service_category" in compute_cuts(insights)
