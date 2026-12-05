"""Export all 10 PRD Section 5 static JSON files into /data."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

from collector.dedupe import load_corpus
from collector.models import utc_now_iso
from discovery.analytics import (
    NEED_CYCLE_TABLE,
    THEME_RUBRIC,
    compute_cuts,
    compute_opportunity_matrix,
    summarize_bias_and_signals,
)
from discovery.extractor import load_extractions
from discovery.golden_set import evaluate_golden_set
from discovery.schema import PROMPT_VERSION, THEME_DEFINITIONS
from discovery.skeptic import run_skeptic_pass

SOURCE_TIERS: dict[str, str] = {
    "S01": "A (Official public feed)",
    "S02": "B (Unofficial opt-in / manual fallback)",
    "S03": "A (Official API / C hand-copied fallback)",
    "S09": "A (Official API / C hand-copied fallback)",
    "S04": "A (Official API - disabled)",
    "S05": "C (Hand-copied only)",
    "S06": "C (Hand-copied only)",
    "S07": "A (Official IR PDFs)",
    "S08": "C (Hand-copied only)",
    "S10": "C (Hand-copied only)",
}

PROMPT_HISTORY: list[dict[str, str]] = [
    {
        "version": "v1.0",
        "date": "2026-12-05",
        "changes": "Initial 8-theme extraction schema with Gemini/Groq/baseline support.",
    },
    {
        "version": "v2.0",
        "date": "2026-12-05",
        "changes": (
            "Aligned to PRD v2: added segment_fit (explicit/inferred/unknown/not_target), "
            "household_type (incl. with_family comparison), discovery_channel, who_turned_to, "
            "outcome, trigger, verbatim quote_verified check, explicit price_discount_out_of_scope "
            "(addressable=0), Wilson 95% intervals, P×L×A×R rubric, and Skeptic pass."
        ),
    },
]


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def export_static_data_bundle(
    *,
    corpus_path: str | Path = "corpus.csv",
    insights_path: str | Path = "extracted_insights.csv",
    compliance_path: str | Path = "compliance_log.csv",
    golden_set_path: str | Path = "golden_set.csv",
    out_dir: str | Path = "data",
) -> dict[str, Path]:
    """Produce all 10 PRD Section 5 JSON files in /data."""
    out = Path(out_dir)
    corpus = load_corpus(corpus_path)
    insights = load_extractions(insights_path)
    corpus_text_by_id = {c.id: c.text for c in corpus}

    skeptic_rows = run_skeptic_pass(insights)
    verdict_map = {r["theme_id"]: r["verdict"] for r in skeptic_rows}
    opportunities = compute_opportunity_matrix(insights, skeptic_verdicts=verdict_map, corpus_text_by_id=corpus_text_by_id)
    cuts = compute_cuts(insights, corpus_text_by_id=corpus_text_by_id)
    summary = summarize_bias_and_signals(insights, corpus_text_by_id=corpus_text_by_id)
    golden_eval = evaluate_golden_set(golden_set_path)

    # 1. items.json
    items_payload = [c.to_csv_row() for c in corpus]
    # 2. extractions.json
    extractions_payload = [i.to_json_dict() for i in insights]
    # 3. assignments.json
    assignments_payload = [
        {
            "item_id": i.item_id,
            "primary_theme": i.opportunity_theme,
            "secondary_theme": None,
            "evidence_quote": i.evidence_quote if i.quote_verified else "",
            "quote_verified": i.quote_verified,
            "link_score": THEME_RUBRIC.get(i.opportunity_theme, (1, 1, ""))[0],
            "addressable": THEME_RUBRIC.get(i.opportunity_theme, (1, 1, ""))[1] > 0,
        }
        for i in insights
        if i.service_category != "investor_context"
    ]
    # 4. themes.json
    by_theme_ids: dict[str, list[str]] = {}
    for i in insights:
        if i.service_category != "investor_context":
            by_theme_ids.setdefault(i.opportunity_theme, []).append(i.item_id)
    themes_payload = [
        {
            "id": row.theme_id,
            "name": row.theme_label,
            "definition": THEME_DEFINITIONS.get(row.theme_id, (row.theme_id, ""))[1],
            "share_pct": row.share_pct,
            "ci_low_pct": row.ci_low_pct,
            "ci_high_pct": row.ci_high_pct,
            "n": row.total_mentions,
            "representative_item_ids": by_theme_ids.get(row.theme_id, [])[:5],
            "cluster_origin": "codebook_v2",
        }
        for row in opportunities
    ]
    # 5. cuts.json
    cuts_payload = cuts
    # 6. opportunities.json
    opportunities_payload = [row.to_dict() for row in opportunities]
    # 7. sources.json
    counts_by_src = Counter(c.source_id for c in corpus)
    sources_rows: list[dict[str, Any]] = []
    comp_path = Path(compliance_path)
    if comp_path.exists():
        with comp_path.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                sid = r.get("source_id", "").strip()
                sources_rows.append(
                    {
                        "source_id": sid,
                        "source_name": r.get("source_name", "").strip(),
                        "method": r.get("method", "").strip(),
                        "tier": SOURCE_TIERS.get(sid, "C (Hand-copied)"),
                        "items": counts_by_src.get(sid, 0),
                        "terms_checked": r.get("terms_checked", "").strip() or "pending",
                        "decision": r.get("decision", "").strip(),
                        "reason": r.get("reason", "").strip(),
                    }
                )
    sources_payload = {
        "generated_at": utc_now_iso(),
        "sources": sources_rows,
        "need_cycle_table": NEED_CYCLE_TABLE,
    }
    # 8. golden_set.json
    golden_rows: list[dict[str, str]] = []
    gs_path = Path(golden_set_path)
    if gs_path.exists():
        with gs_path.open("r", encoding="utf-8", newline="") as fh:
            golden_rows = list(csv.DictReader(fh))
    golden_payload = {
        "evaluation": golden_eval,
        "items": golden_rows,
    }
    # 9. skeptic.json
    skeptic_payload = skeptic_rows
    # 10. evidence.json
    evidence_payload = {
        "generated_at": utc_now_iso(),
        "data_mode": "real" if len(corpus) > 0 else "sample",
        "prompt_version": PROMPT_VERSION,
        "quality_tiles": {
            "quote_match_rate_pct": summary["quote_match_rate_pct"],
            "failed_extractions": sum(1 for i in insights if not i.quote_verified),
            "two_model_disagreement_pct": None,
            "golden_set_size": golden_eval["total_rows"],
            "golden_set_labelled": golden_eval["labelled_rows"],
        },
        "corrections": golden_eval["corrections"],
        "prompt_versions": PROMPT_HISTORY,
    }

    written: dict[str, Path] = {}
    files = {
        "items": (out / "items.json", items_payload),
        "extractions": (out / "extractions.json", extractions_payload),
        "assignments": (out / "assignments.json", assignments_payload),
        "themes": (out / "themes.json", themes_payload),
        "cuts": (out / "cuts.json", cuts_payload),
        "opportunities": (out / "opportunities.json", opportunities_payload),
        "sources": (out / "sources.json", sources_payload),
        "golden_set": (out / "golden_set.json", golden_payload),
        "skeptic": (out / "skeptic.json", skeptic_payload),
        "evidence": (out / "evidence.json", evidence_payload),
    }
    for key, (path, payload) in files.items():
        _write_json(path, payload)
        written[key] = path

    return written
