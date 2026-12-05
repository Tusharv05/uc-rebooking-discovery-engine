"""Skeptic pass (PRD 4.3, 4.5, 5): challenges each opportunity with counter-evidence and verdict."""

from __future__ import annotations

from collections import Counter
from typing import Any, Sequence

from collector.apple import star_band_for_rating
from discovery.analytics import OpportunityRow, compute_opportunity_matrix
from discovery.schema import ExtractedInsight


def run_skeptic_pass(insights: Sequence[ExtractedInsight]) -> list[dict[str, Any]]:
    """Evaluate every opportunity theme critically and assign Keep / Keep with caveat / Downgraded / Cut / Out of scope."""
    consumer = [i for i in insights if i.service_category != "investor_context"]
    matrix: list[OpportunityRow] = compute_opportunity_matrix(consumer)

    by_theme: dict[str, list[ExtractedInsight]] = {}
    for item in consumer:
        by_theme.setdefault(item.opportunity_theme, []).append(item)

    results: list[dict[str, Any]] = []
    for row in matrix:
        items = by_theme.get(row.theme_id, [])
        src_counts = dict(Counter(i.source_id for i in items))
        n_sources = len(src_counts)
        explicit_count = sum(1 for i in items if i.segment_fit == "explicit")
        inferred_count = sum(1 for i in items if i.segment_fit == "inferred")
        low_pct = round(row.low_star_count / max(1, row.total_mentions) * 100.0, 1)

        counter_evidence: list[str] = []
        alternatives: list[str] = []

        if row.addressable_score == 0:
            verdict = "Out of scope"
            counter_evidence.append(
                "Requires price cuts, coupons, memberships, or professional-pay changes, which are prohibited by project constraints."
            )
            alternatives.append("Reframe only the transparency/clarity portion under 'Upfront Scope & Add-On Clarity'.")
        else:
            if row.total_mentions < 30:
                counter_evidence.append(f"Small sample (n={row.total_mentions} < 30); treat as anecdotal until interviews confirm.")
            if n_sources < 2:
                counter_evidence.append(f"Appears in only {n_sources} source type; risk of single-platform bias.")
            if explicit_count < 5:
                counter_evidence.append(
                    f"Only {explicit_count} items explicitly state young-pro living context ({inferred_count} inferred); primary interviews must confirm segment fit."
                )
            if low_pct >= 65.0:
                counter_evidence.append(
                    f"Heavily skewed toward 1-2 star complaints ({low_pct}%); may reflect operational failure rather than silent non-return."
                )
                alternatives.append("Operational supply/training variance rather than a customer-side product gap.")
            elif row.satisfied_share_pct >= 70.0:
                alternatives.append(
                    "High 4-5 star share could partly reflect short generic praise reviews where the customer simply did not state a complaint."
                )

            if row.theme_id == "other":
                verdict = "Cut"
                counter_evidence.append("Catch-all bucket without a specific customer-side mechanism.")
            elif row.score >= 180 and row.total_mentions >= 30 and explicit_count >= 10:
                verdict = "Keep"
            elif row.score >= 100 and row.total_mentions >= 30:
                verdict = "Keep with caveat"
            elif row.score >= 40:
                verdict = "Downgraded"
            else:
                verdict = "Cut"

        if not counter_evidence:
            counter_evidence.append("No major structural flaw detected, though public data cannot prove causality without user interviews.")
        if not alternatives:
            alternatives.append("Natural category need-cycle > 90 days may explain non-return independently of product experience.")

        results.append(
            {
                "theme_id": row.theme_id,
                "theme_label": row.theme_label,
                "score": row.score,
                "n": row.total_mentions,
                "per_source_breakdown": src_counts,
                "explicit_segment_n": explicit_count,
                "inferred_segment_n": inferred_count,
                "counter_evidence": counter_evidence,
                "alternative_explanations": alternatives,
                "verdict": verdict,
            }
        )

    return results
