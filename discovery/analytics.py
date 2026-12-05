"""PRD v2 quantitative rubric: Wilson 95% intervals, P×L×A×R scoring, cuts, and need-cycle table."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any, Sequence

from collector.apple import star_band_for_rating
from collector.models import CorpusItem
from discovery.schema import THEME_DEFINITIONS, THEME_LABELS, ExtractedInsight, is_instahelp_text

# PRD 4.3 rubric constants:
# Addressable: 5 = fully through info/timing/reminders/planning/clarity; 3 = partly; 0 = price/discount/membership/pro-side (Out of scope)
# Link: 5 = writer ties directly to booking again or not; 3 = plausible; 1 = no link stated
THEME_RUBRIC: dict[str, tuple[int, int, str]] = {
    "post_service_memory_gap": (
        5,
        5,
        "Directly tied to 90-day drop-off after a completed job; fully addressable via post-service care cards & maintenance timelines.",
    ),
    "single_category_mental_model": (
        5,
        5,
        "Directly limits cross-category repeat; fully addressable via contextual flat/season discovery cues without discounts.",
    ),
    "coordination_and_slot_friction": (
        3,
        3,
        "Plausible repeat deterrent for busy 9-7 young professionals; partly addressable via smart weekend/evening slot planning & flatmate sharing.",
    ),
    "upfront_scope_and_addon_clarity": (
        5,
        5,
        "Directly causes hesitation to rebook; fully addressable via upfront scope/inclusion checklists and add-on clarity (no price change).",
    ),
    "quality_and_rebooking_anxiety": (
        5,
        3,
        "Directly drives rebooking hesitation; partly addressable from customer side via saved job history & rebook-same-pro preference.",
    ),
    "move_in_seasonal_episodic_only": (
        3,
        5,
        "Episodic usage naturally misses the 90-day window; addressable via move-in checklists and seasonal prep reminders.",
    ),
    "post_service_support_and_warranty_friction": (
        5,
        3,
        "Erodes trust after payment; partly addressable via clearer post-booking status and self-serve follow-up guidance.",
    ),
    "local_trust_and_habit_default": (
        5,
        3,
        "Directly pulls repeat bookings outside the app; partly addressable via faster repeat workflows and flat-context checklists.",
    ),
    "price_discount_out_of_scope": (
        5,
        0,
        "Out of scope: depends on price cuts, coupons, memberships, or professional-pay changes (scored 0 on Addressable per PRD).",
    ),
    "other": (
        1,
        1,
        "General feedback without a specific customer-side repeat mechanism.",
    ),
}

# PRD 4.4 Bias 2: Natural need-cycle by core category against the 90-day repeat window
NEED_CYCLE_TABLE: list[dict[str, str]] = [
    {
        "category": "Salon & Grooming",
        "natural_cycle": "3–6 weeks",
        "fits_90_day_window": "Yes (2–3x inside 90d)",
        "silent_non_return_risk": "Medium — switches to neighbourhood salon if slot friction or no nudge.",
    },
    {
        "category": "Deep Cleaning (Bathroom / Kitchen / Sofa)",
        "natural_cycle": "6–12 weeks (shared/bachelor flats)",
        "fits_90_day_window": "Borderline (1x inside 90d)",
        "silent_non_return_risk": "High — defaults to daily maid or postpones until move-out/guests.",
    },
    {
        "category": "AC & Appliance Servicing",
        "natural_cycle": "6–12 months (seasonal)",
        "fits_90_day_window": "No (same-category > 90d)",
        "silent_non_return_risk": "Very High — must cross-sell another core category within 90 days.",
    },
    {
        "category": "Plumbing & Electrical",
        "natural_cycle": "Ad-hoc / breakdown-driven",
        "fits_90_day_window": "Unpredictable",
        "silent_non_return_risk": "Very High — young pros ask landlord, broker, or society electrician first.",
    },
    {
        "category": "Pest Control",
        "natural_cycle": "4–6 months",
        "fits_90_day_window": "No (same-category > 90d)",
        "silent_non_return_risk": "High — booked once on move-in, then forgotten.",
    },
    {
        "category": "Painting & Carpentry",
        "natural_cycle": "12–24 months (move-in/out)",
        "fits_90_day_window": "No (same-category > 90d)",
        "silent_non_return_risk": "Very High — episodic flat-setup trigger only.",
    },
]


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Compute Wilson 95% confidence interval (low_pct, high_pct) in [0, 100]."""
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) / n) + (z * z) / (4.0 * n * n))
    low = max(0.0, (center - half) * 100.0)
    high = min(100.0, (center + half) * 100.0)
    return (round(low, 1), round(high, 1))


def prevalence_to_score(share_pct: float) -> int:
    """PRD 4.3 prevalence mapping: <8%=1; 8-13%=2; 14-17%=3; 18-23%=4; >=24%=5."""
    if share_pct < 8.0:
        return 1
    if share_pct < 14.0:
        return 2
    if share_pct < 18.0:
        return 3
    if share_pct < 24.0:
        return 4
    return 5


@dataclass(slots=True)
class OpportunityRow:
    """PRD v2 quantified opportunity row with P×L×A×R rubric and Wilson 95% interval."""

    theme_id: str
    theme_label: str
    definition: str
    total_mentions: int
    share_pct: float
    ci_low_pct: float
    ci_high_pct: float
    low_star_count: int
    mid_star_count: int
    high_star_count: int
    unrated_count: int
    satisfied_share_pct: float
    target_segment_count: int
    target_segment_share_pct: float
    prevalence_score: int
    link_score: int
    addressable_score: int
    reach_score: int
    score: int
    skeptic_verdict: str
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def filter_core_consumer(
    insights: Sequence[ExtractedInsight],
    corpus_text_by_id: dict[str, str] | None = None,
) -> tuple[list[ExtractedInsight], int]:
    """Return (core_consumer_insights, instahelp_excluded_count), excluding S07 and InstaHelp."""
    core: list[ExtractedInsight] = []
    instahelp_excluded = 0
    for item in insights:
        if item.service_category == "investor_context":
            continue
        full_text = (corpus_text_by_id or {}).get(item.item_id, "")
        if is_instahelp_text(full_text) or is_instahelp_text(item.evidence_quote):
            instahelp_excluded += 1
            continue
        core.append(item)
    return core, instahelp_excluded


def compute_opportunity_matrix(
    insights: Sequence[ExtractedInsight],
    *,
    skeptic_verdicts: dict[str, str] | None = None,
    corpus_text_by_id: dict[str, str] | None = None,
) -> list[OpportunityRow]:
    """Compute PRD 4.3 Opportunity Table: Score = prevalence × link × addressable × reach (each 1-5, 0 if out of scope)."""
    consumer, _ = filter_core_consumer(insights, corpus_text_by_id)
    total = len(consumer)
    if total == 0:
        return []

    target_items = [i for i in consumer if i.segment_fit in {"explicit", "inferred"}]
    target_total = len(target_items)

    by_theme: dict[str, list[ExtractedInsight]] = {}
    for item in consumer:
        by_theme.setdefault(item.opportunity_theme, []).append(item)

    rows: list[OpportunityRow] = []
    for theme_id, items in by_theme.items():
        count = len(items)
        share_pct = round(count / total * 100.0, 1)
        ci_low, ci_high = wilson_ci(count, total)

        low = sum(1 for i in items if star_band_for_rating(i.star_rating) == "1-2")
        mid = sum(1 for i in items if star_band_for_rating(i.star_rating) == "3")
        high = sum(1 for i in items if star_band_for_rating(i.star_rating) == "4-5")
        unrated = count - (low + mid + high)

        rated = low + mid + high
        satisfied_share = round((high / rated * 100.0) if rated else 0.0, 1)

        seg_count = sum(1 for i in items if i.segment_fit in {"explicit", "inferred"})
        seg_share = round((seg_count / target_total * 100.0) if target_total else share_pct, 1)

        p_score = prevalence_to_score(share_pct)
        l_score, a_score, rationale = THEME_RUBRIC.get(theme_id, (1, 1, ""))
        r_score = prevalence_to_score(seg_share)
        total_score = p_score * l_score * a_score * r_score

        if a_score == 0:
            default_verdict = "Out of scope"
        elif total_score >= 180 and count >= 30:
            default_verdict = "Keep"
        elif total_score >= 75:
            default_verdict = "Keep with caveat"
        elif total_score >= 25:
            default_verdict = "Downgraded"
        else:
            default_verdict = "Cut"

        verdict = (skeptic_verdicts or {}).get(theme_id, default_verdict)
        label, definition = THEME_DEFINITIONS.get(theme_id, (theme_id, ""))

        rows.append(
            OpportunityRow(
                theme_id=theme_id,
                theme_label=label,
                definition=definition,
                total_mentions=count,
                share_pct=share_pct,
                ci_low_pct=ci_low,
                ci_high_pct=ci_high,
                low_star_count=low,
                mid_star_count=mid,
                high_star_count=high,
                unrated_count=unrated,
                satisfied_share_pct=satisfied_share,
                target_segment_count=seg_count,
                target_segment_share_pct=seg_share,
                prevalence_score=p_score,
                link_score=l_score,
                addressable_score=a_score,
                reach_score=r_score,
                score=total_score,
                skeptic_verdict=verdict,
                rationale=rationale,
            )
        )

    rows.sort(key=lambda r: (-r.score, -r.total_mentions))
    return rows


def compute_cuts(
    insights: Sequence[ExtractedInsight],
    corpus_text_by_id: dict[str, str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Precompute theme shares across PRD 4.2 dimensions with n, Wilson CI, and Anecdotal flags."""
    consumer, _ = filter_core_consumer(insights, corpus_text_by_id)

    def _group_val(item: ExtractedInsight, dim: str) -> str:
        if dim == "star_band":
            return star_band_for_rating(item.star_rating) if item.star_rating else "unrated"
        val = getattr(item, dim, "") or "unknown"
        return str(val).strip() or "unknown"

    dimensions = (
        "service_category",
        "city_hint",
        "household_type",
        "discovery_channel",
        "star_band",
        "source_id",
        "outcome",
    )

    cuts: dict[str, list[dict[str, Any]]] = {}
    for dim in dimensions:
        grouped: dict[str, list[ExtractedInsight]] = {}
        for item in consumer:
            grouped.setdefault(_group_val(item, dim), []).append(item)

        dim_rows: list[dict[str, Any]] = []
        for group_name, items in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
            n = len(items)
            theme_counts = Counter(i.opportunity_theme for i in items)
            top_themes = []
            for tid, cnt in theme_counts.most_common(5):
                lo, hi = wilson_ci(cnt, n)
                top_themes.append(
                    {
                        "theme_id": tid,
                        "theme_label": THEME_LABELS.get(tid, tid),
                        "count": cnt,
                        "share_pct": None if n < 10 else round(cnt / n * 100.0, 1),
                        "ci_low_pct": None if n < 10 else lo,
                        "ci_high_pct": None if n < 10 else hi,
                    }
                )
            dim_rows.append(
                {
                    "group": group_name,
                    "n": n,
                    "anecdotal": n < 30,
                    "hide_pct": n < 10,
                    "themes": top_themes,
                }
            )
        cuts[dim] = dim_rows

    return cuts


def summarize_bias_and_signals(
    insights: Sequence[ExtractedInsight],
    corpus_text_by_id: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Compute high-level consumer summary metrics for the dashboard & Evidence Log."""
    consumer, instahelp_excluded = filter_core_consumer(insights, corpus_text_by_id)
    investor = [i for i in insights if i.service_category == "investor_context"]

    bands = Counter(
        star_band_for_rating(i.star_rating) if i.star_rating else "unrated"
        for i in consumer
    )
    outcomes = Counter(i.outcome for i in consumer)
    who_counts = Counter(i.who_turned_to for i in consumer)
    categories = Counter(i.service_category for i in consumer)
    segment_fits = Counter(i.segment_fit for i in consumer)
    households = Counter(i.household_type for i in consumer)

    verified_count = sum(1 for i in insights if i.quote_verified)
    quote_match_rate = round(verified_count / len(insights) * 100.0, 1) if insights else 0.0

    return {
        "total_items": len(consumer) + len(investor),
        "consumer_items": len(consumer),
        "investor_chunks": len(investor),
        "instahelp_excluded_count": instahelp_excluded,
        "star_bands": dict(bands),
        "outcomes": dict(outcomes),
        "who_turned_to": dict(who_counts),
        "service_categories": dict(categories),
        "segment_fit": dict(segment_fits),
        "household_type": dict(households),
        "uc_mentioned_true": sum(1 for i in consumer if i.uc_mentioned),
        "uc_mentioned_false": sum(1 for i in consumer if not i.uc_mentioned),
        "went_local_count": sum(1 for i in consumer if i.outcome == "went_local"),
        "quote_match_rate_pct": quote_match_rate,
    }


_INVESTOR_SIGNAL_RE = re.compile(
    r"\b(repeat|retention|cohort|ntv|net\s*transaction\s*value|frequency|cross[\s-]?sell|multi[\s-]?category|instahelp|core\s*categor|annual\s*transacting)\b",
    re.I,
)


def extract_investor_highlights(corpus: Sequence[CorpusItem], max_items: int = 12) -> list[dict[str, str]]:
    """Surface the highest-signal Urban Company investor passages on repeat behavior & cohorts."""
    scored: list[tuple[int, CorpusItem]] = []
    for item in corpus:
        if item.source_id != "S07":
            continue
        hits = len(_INVESTOR_SIGNAL_RE.findall(item.text))
        if hits >= 2:
            scored.append((hits, item))

    scored.sort(key=lambda pair: -pair[0])
    return [
        {
            "source_ref": item.url,
            "signal_hits": str(hits),
            "excerpt": item.text[:600] + ("..." if len(item.text) > 600 else ""),
        }
        for hits, item in scored[:max_items]
    ]
