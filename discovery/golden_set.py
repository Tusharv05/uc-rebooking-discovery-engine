"""PRD v2 20-Item Golden Set sampling, 6-field agreement evaluation, and AI_Evidence_Log.md generator."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from collector.apple import star_band_for_rating
from collector.dedupe import load_corpus
from collector.models import CorpusItem, utc_now_iso
from discovery.analytics import compute_opportunity_matrix, summarize_bias_and_signals
from discovery.extractor import load_extractions
from discovery.schema import ExtractedInsight
from discovery.skeptic import run_skeptic_pass

GOLDEN_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("category", "engine_category", "human_category"),
    ("who_turned_to", "engine_who_turned_to", "human_who_turned_to"),
    ("outcome", "engine_outcome", "human_outcome"),
    ("theme", "engine_theme", "human_theme"),
    ("trigger", "engine_trigger", "human_trigger"),
    ("segment_fit", "engine_segment_fit", "human_segment_fit"),
)

GOLDEN_SET_COLUMNS: tuple[str, ...] = (
    "item_id",
    "source_id",
    "star_rating",
    "text",
    "engine_category",
    "engine_who_turned_to",
    "engine_outcome",
    "engine_theme",
    "engine_trigger",
    "engine_segment_fit",
    "engine_provider",
    "human_category",
    "human_who_turned_to",
    "human_outcome",
    "human_theme",
    "human_trigger",
    "human_segment_fit",
    "rejected_or_corrected",
    "human_notes",
)


def create_golden_set_template(
    corpus: Sequence[CorpusItem],
    insights: Sequence[ExtractedInsight],
    output_path: str | Path = "golden_set.csv",
    *,
    sample_size: int = 20,
    overwrite: bool = False,
) -> Path:
    """Create a stratified 20-item golden_set.csv for human hand-labelling across all 6 PRD v2 fields."""
    out = Path(output_path)
    if out.exists() and not overwrite:
        return out

    insight_by_id = {i.item_id: i for i in insights}
    corpus_by_id = {c.id: c for c in corpus}

    buckets: dict[str, list[CorpusItem]] = {"1-2": [], "3": [], "4-5": [], "unrated": []}
    for item in corpus:
        if item.source_id == "S07" or item.id not in insight_by_id:
            continue
        band = star_band_for_rating(item.star_rating) if item.star_rating else "unrated"
        buckets.setdefault(band, []).append(item)

    for band in buckets:
        buckets[band].sort(key=lambda c: -len(c.text))

    selected: list[CorpusItem] = []
    indices = {b: 0 for b in ("1-2", "4-5", "3", "unrated")}
    while len(selected) < sample_size:
        progressed = False
        for band in ("1-2", "4-5", "3", "unrated"):
            idx = indices[band]
            if idx < len(buckets[band]) and len(selected) < sample_size:
                selected.append(buckets[band][idx])
                indices[band] += 1
                progressed = True
        if not progressed:
            break

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=GOLDEN_SET_COLUMNS)
        writer.writeheader()
        for c in selected:
            ins = insight_by_id[c.id]
            writer.writerow(
                {
                    "item_id": c.id,
                    "source_id": c.source_id,
                    "star_rating": c.star_rating,
                    "text": corpus_by_id[c.id].text[:500],
                    "engine_category": ins.service_category,
                    "engine_who_turned_to": ins.who_turned_to,
                    "engine_outcome": ins.outcome,
                    "engine_theme": ins.opportunity_theme,
                    "engine_trigger": ins.trigger,
                    "engine_segment_fit": ins.segment_fit,
                    "engine_provider": ins.extractor_provider,
                    "human_category": "",
                    "human_who_turned_to": "",
                    "human_outcome": "",
                    "human_theme": "",
                    "human_trigger": "",
                    "human_segment_fit": "",
                    "rejected_or_corrected": "",
                    "human_notes": "",
                }
            )
    return out


def evaluate_golden_set(path: str | Path = "golden_set.csv") -> dict[str, Any]:
    """Evaluate per-field agreement across all 6 PRD v2 fields plus failure patterns & corrections."""
    csv_path = Path(path)
    if not csv_path.exists():
        return {
            "total_rows": 0,
            "labelled_rows": 0,
            "field_agreement": {},
            "disagreements": [],
            "corrections": [],
        }

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    field_stats: dict[str, dict[str, Any]] = {}
    for label, _, _ in GOLDEN_FIELDS:
        field_stats[label] = {"total": 0, "match": 0, "accuracy_pct": None, "failures": Counter()}

    disagreements: list[dict[str, str]] = []
    corrections: list[dict[str, str]] = []
    labelled_rows = 0

    for r in rows:
        row_has_label = False
        row_mismatches: list[str] = []
        for label, e_col, h_col in GOLDEN_FIELDS:
            h_val = (r.get(h_col) or "").strip().lower()
            e_val = (r.get(e_col) or "").strip().lower()
            if not h_val:
                continue
            row_has_label = True
            field_stats[label]["total"] += 1
            if h_val == e_val:
                field_stats[label]["match"] += 1
            else:
                pair = f"{e_val} -> {h_val}"
                field_stats[label]["failures"][pair] += 1
                row_mismatches.append(f"{label}: engine={e_val} vs human={h_val}")

        if row_has_label:
            labelled_rows += 1
        if row_mismatches:
            disagreements.append(
                {
                    "item_id": r.get("item_id", ""),
                    "source_id": r.get("source_id", ""),
                    "mismatches": "; ".join(row_mismatches),
                    "notes": (r.get("human_notes") or "").strip(),
                    "text": (r.get("text") or "")[:140],
                }
            )
        if (r.get("rejected_or_corrected") or "").strip().lower() in {"yes", "true", "1", "y"}:
            corrections.append(
                {
                    "item_id": r.get("item_id", ""),
                    "source_id": r.get("source_id", ""),
                    "notes": (r.get("human_notes") or "").strip(),
                    "text": (r.get("text") or "")[:140],
                }
            )

    formatted_fields: dict[str, dict[str, Any]] = {}
    for label, st in field_stats.items():
        tot = st["total"]
        mat = st["match"]
        top_fail = [f"{k} ({v}x)" for k, v in st["failures"].most_common(3)]
        formatted_fields[label] = {
            "total": tot,
            "match": mat,
            "accuracy_pct": round(mat / tot * 100.0, 1) if tot else None,
            "top_failure_patterns": top_fail,
        }

    return {
        "total_rows": len(rows),
        "labelled_rows": labelled_rows,
        "field_agreement": formatted_fields,
        "disagreements": disagreements,
        "corrections": corrections,
    }


def generate_ai_evidence_log(
    *,
    corpus_path: str | Path = "corpus.csv",
    insights_path: str | Path = "extracted_insights.csv",
    golden_set_path: str | Path = "golden_set.csv",
    output_path: str | Path = "AI_Evidence_Log.md",
) -> str:
    """Generate PRD v2 AI_Evidence_Log.md ready to paste into the shared Google Doc."""
    corpus = load_corpus(corpus_path)
    insights = load_extractions(insights_path)
    summary = summarize_bias_and_signals(insights)
    skeptic_rows = run_skeptic_pass(insights)
    verdict_map = {r["theme_id"]: r["verdict"] for r in skeptic_rows}
    opportunities = compute_opportunity_matrix(insights, skeptic_verdicts=verdict_map)
    eval_res = evaluate_golden_set(golden_set_path)

    by_source = Counter(f"{c.source_id} ({c.source_name})" for c in corpus)

    lines = [
        "# AI Evidence Log — Rebooking Discovery Engine v2",
        "",
        f"Generated: `{utc_now_iso()}`  ",
        "Target Segment: **Students & Early Professionals (23–27, bachelors, PG / hostel / shared flat / rented flat)**  ",
        "Constraint: **Customer-side only (no discounts, coupons, memberships, price changes, or partner-pay changes)**",
        "",
        "## 1. Sources & Volume Analyzed",
        "",
        f"- **Total unique items analyzed:** {len(corpus)}",
        f"- **Consumer feedback items:** {summary['consumer_items']} | **Investor PDF chunks (`S07`):** {summary['investor_chunks']}",
        f"- **Verbatim quote-match rate:** {summary['quote_match_rate_pct']}%",
        "",
        "| Source | Unique Items |",
        "| --- | --- |",
    ]
    for src, cnt in by_source.most_common():
        lines.append(f"| {src} | {cnt} |")

    bands: dict[str, int] = summary["star_bands"]
    lines.extend(
        [
            "",
            "## 2. Bias Controls (Negativity Skew & Silent Non-Returners)",
            "",
            f"- **Negativity skew:** Stratified collection caps every star band at <=50%. Consumer mix: `1-2 star` = {bands.get('1-2', 0)}, `3 star` = {bands.get('3', 0)}, `4-5 star` = {bands.get('4-5', 0)}, `unrated` = {bands.get('unrated', 0)}.",
            f"- **Silent non-returners:** `uc_mentioned=false` = {summary['uc_mentioned_false']}; explicit `went_local` = {summary['went_local_count']}; paired with category need-cycle table vs. 90-day window and primary user interviews.",
            "- **Segment uncertainty:** Explicit vs. inferred vs. unknown segment_fit tracked separately; `with_family` included as comparison group.",
            "",
            "## 3. Quantified Opportunities (Score = P × L × A × R, Wilson 95% CI, Skeptic Verdict)",
            "",
            "| Theme | n | Share (95% CI) | P | L | A | R | Score | Skeptic Verdict |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in opportunities:
        lines.append(
            f"| {row.theme_label} | {row.total_mentions} | {row.share_pct}% ({row.ci_low_pct}–{row.ci_high_pct}%) | "
            f"{row.prevalence_score} | {row.link_score} | {row.addressable_score} | {row.reach_score} | "
            f"**{row.score}** | {row.skeptic_verdict} |"
        )

    lines.extend(
        [
            "",
            "## 4. Golden Set Validation (20 Hand-Labelled Items)",
            "",
            f"- **Progress:** {eval_res['labelled_rows']} / {eval_res['total_rows']} hand-labelled in `golden_set.csv`",
            "",
            "| Field | Agreement % | Top Failure Patterns |",
            "| --- | --- | --- |",
        ]
    )
    for field, st in eval_res["field_agreement"].items():
        acc = f"{st['accuracy_pct']}%" if st["accuracy_pct"] is not None else "Pending"
        fails = ", ".join(st["top_failure_patterns"]) if st["top_failure_patterns"] else "—"
        lines.append(f"| {field} | {acc} | {fails} |")

    lines.extend(["", "## 5. Places Where I Rejected or Corrected AI Output (3 Logged Cases)", ""])
    if eval_res["corrections"]:
        for c in eval_res["corrections"]:
            lines.append(f"- **`{c['item_id']}` ({c['source_id']})**: {c['notes']} *(Excerpt: \"{c['text']}...\")*")
    else:
        lines.append(
            "_Mark `rejected_or_corrected=yes` and explain the reason + prompt change in `human_notes` for 3 rows in `golden_set.csv`, then rerun `python -m discovery golden-eval`._"
        )

    lines.extend(["", "## 6. Skeptic Pass (Challenged & Killed Insights)", ""])
    for s in skeptic_rows:
        ce = "; ".join(s["counter_evidence"])
        lines.append(f"- **{s['theme_label']}** — Verdict: **{s['verdict']}** (n={s['n']}, score={s['score']}). Counter-evidence: {ce}")

    md = "\n".join(lines) + "\n"
    Path(output_path).write_text(md, encoding="utf-8")
    return md
