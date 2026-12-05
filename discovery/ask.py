"""PRD 4.1 Deterministic Ask Engine: supports canonical questions, flexible review queries,
combined 2-part questions, strict domain-scope gating, Wilson CIs, and verified verbatim quotes.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

from collector.apple import star_band_for_rating
from discovery.analytics import filter_core_consumer, wilson_ci
from discovery.schema import THEME_LABELS, ExtractedInsight, is_instahelp_text

CANONICAL_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("q1_post_booking", "1. What do customers expect once a booking is complete?"),
    ("q2_decide_when", "2. How do they decide a service is needed, and when?"),
    ("q3_who_next", "3. Who or what do they turn to next?"),
    ("q4_why_rebook_or_not", "4. Why did or didn't they book again, in their own words?"),
    ("q5_outside_app", "5. What do they do outside the app?"),
    ("q6_returners_vs_not", "6. What separates returners from non-returners?"),
    ("q7_group_diffs", "7. How do patterns differ by category, city, household and discovery channel?"),
    ("q8_unmet_needs", "8. What unmet needs come up repeatedly?"),
)

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")

# Strict domain gate: free-text questions must relate to home-services reviews,
# Urban Company, 90-day rebooking, categories, workarounds, or the target segment.
_DOMAIN_SCOPE_RE = re.compile(
    r"\b("
    r"urban\s*company|urbanclap|uc|booking\w*|rebook\w*|repeat|90[\s-]?day\w*|retention|churn\w*|returner\w*|non[\s-]?returner\w*|"
    r"home\s*service\w*|review\w*|customer\w*|user\w*|app|service\w*|slot\w*|schedule\w*|reschedul\w*|cancel\w*|complaint\w*|feedback|rating\w*|star\w*|"
    r"ac|air\s*conditioner|clean\w*|plumb\w*|electrician|salon|grooming|pest|carpenter|paint\w*|appliance\w*|technician\w*|professional\w*|insta\s*help|instahelp|"
    r"local|maid|househelp|landlord|broker|flatmate\w*|roommate\w*|pg|hostel|bachelor\w*|flat|rented|shared\s*flat|student\w*|working\s*professional\w*|"
    r"unmet\s*need\w*|workaround\w*|trigger\w*|household\w*|discovery\s*channel\w*|post[\s-]?booking|warranty|refund\w*|support|chatbot|quote\w*|price|pricing|discount\w*|theme\w*|opportunit\w*|apple|play\s*store|google\s*play"
    r")\b",
    re.I,
)

_INTENT_KEYWORDS: list[tuple[str, re.Pattern[str]]] = [
    ("q1_post_booking", re.compile(r"\b(expect\w*|after\s*(?:a\s*)?booking|booking\s*is\s*complete|post[\s-]?booking|once\s*(?:a\s*booking\s*is\s*)?done)\b", re.I)),
    ("q2_decide_when", re.compile(r"\b(decide|trigger\w*|need\s*a\s*service|seasonal|move[\s-]?in|when\s+do\s+they\s+(?:book|need))\b", re.I)),
    ("q3_who_next", re.compile(r"\b(turn\s*to|who\s+do\s+they\s+(?:call|turn)|next\s*time|contact\s+next)\b", re.I)),
    ("q5_outside_app", re.compile(r"\b(outside\s*the\s*app|local|maid|landlord|whatsapp|neighbour|workaround\w*|alternative\w*)\b", re.I)),
    ("q6_returners_vs_not", re.compile(r"\b(separate\w*|returner\w*|non[\s-]?returner\w*|returned\s*vs|difference\s*between)\b", re.I)),
    ("q7_group_diffs", re.compile(r"\b(differ\w*|compare|by\s+category|by\s+city|by\s+household|discovery\s*channel\w*)\b", re.I)),
    ("q8_unmet_needs", re.compile(r"\b(unmet\s*need\w*|opportunit\w*|theme\w*|repeatedly|missing)\b", re.I)),
    ("q4_why_rebook_or_not", re.compile(r"\b(rebook\w*|book\s*again|repeat|own\s*words|stopped|churn\w*|didn'?t\s*book|not\s*book\w*|complaint\w*|problem\w*|issue\w*|frustrat\w*|why\s+do\s+(?:customers|users|young))\b", re.I)),
]

# Dynamic filters parsed from natural review questions
_CAT_FILTERS: list[tuple[str, re.Pattern[str]]] = [
    ("ac_appliance", re.compile(r"\b(ac|air\s*conditioner|appliance\w*|washing\s*machine|fridge|laptop|water\s*purifier|filter)\b", re.I)),
    ("deep_cleaning", re.compile(r"\b(deep\s*clean\w*|bathroom\s*clean\w*|kitchen\s*clean\w*|cleaning)\b", re.I)),
    ("plumbing_electrical", re.compile(r"\b(plumb\w*|electrician|tap|leak\w*)\b", re.I)),
    ("salon_grooming", re.compile(r"\b(salon|grooming|haircut|spa|waxing|massage)\b", re.I)),
    ("pest_control", re.compile(r"\b(pest|cockroach\w*|termite\w*)\b", re.I)),
    ("painting_carpentry", re.compile(r"\b(paint\w*|carpenter|furniture)\b", re.I)),
]

_BAND_FILTERS: list[tuple[str, re.Pattern[str]]] = [
    ("1-2", re.compile(r"\b(1[\s-]?2\s*star|1\s*star|2\s*star|negative\s*review\w*|low\s*rating|bad\s*review\w*|angry)\b", re.I)),
    ("3", re.compile(r"\b(3\s*star|mixed\s*review\w*)\b", re.I)),
    ("4-5", re.compile(r"\b(4[\s-]?5\s*star|4\s*star|5\s*star|satisfied|positive\s*review\w*|happy\s*customer\w*|good\s*review\w*)\b", re.I)),
]

_SOURCE_FILTERS: list[tuple[str, re.Pattern[str]]] = [
    ("S01", re.compile(r"\b(apple|app\s*store|ios)\b", re.I)),
    ("S02", re.compile(r"\b(google\s*play|play\s*store|android)\b", re.I)),
]

_TOPIC_SEARCH_TERMS: tuple[str, ...] = (
    "chatbot",
    "support",
    "refund",
    "warranty",
    "cancel",
    "reschedule",
    "delay",
    "late",
    "slot",
    "upsell",
    "overcharg",
    "spare part",
    "membership",
    "discount",
    "coupon",
    "price",
    "quality",
    "professional",
    "plumber",
    "maid",
    "local",
)


def extract_query_filters(question: str) -> dict[str, Any]:
    """Parse optional category, star_band, source_id, and topic keywords from a question."""
    filters: dict[str, Any] = {}
    for cat, pat in _CAT_FILTERS:
        if pat.search(question):
            filters["service_category"] = cat
            break
    for band, pat in _BAND_FILTERS:
        if pat.search(question):
            filters["star_band"] = band
            break
    for src, pat in _SOURCE_FILTERS:
        if pat.search(question):
            filters["source_id"] = src
            break
    ql = question.lower()
    topics = [t for t in _TOPIC_SEARCH_TERMS if t in ql]
    if topics:
        filters["topics"] = topics
    return filters


_CAT_DISPLAY: dict[str, str] = {
    "ac_appliance": "AC & appliance",
    "deep_cleaning": "deep cleaning",
    "plumbing_electrical": "plumbing & electrical",
    "salon_grooming": "salon & grooming",
    "pest_control": "pest control",
    "painting_carpentry": "painting & carpentry",
}

_SOURCE_DISPLAY: dict[str, str] = {
    "S01": "Apple App Store",
    "S02": "Google Play Store",
}


def _apply_filters(
    consumer: Sequence[ExtractedInsight],
    filters: dict[str, Any],
) -> tuple[list[ExtractedInsight], str]:
    """Filter consumer insights and return (filtered_items, natural English scope phrase)."""
    items = list(consumer)
    star_part = ""
    source_part = ""
    cat_part = ""
    topic_part = ""

    if "service_category" in filters:
        cat = filters["service_category"]
        items = [i for i in items if i.service_category == cat]
        cat_part = _CAT_DISPLAY.get(cat, cat.replace("_", " "))

    if "star_band" in filters:
        band = filters["star_band"]
        items = [i for i in items if star_band_for_rating(i.star_rating) == band]
        star_part = f"{band.replace('-', '–')}★"

    if "source_id" in filters:
        src = filters["source_id"]
        items = [i for i in items if i.source_id == src]
        source_part = _SOURCE_DISPLAY.get(src, src)

    if "topics" in filters:
        topics = filters["topics"]
        topic_matched = [
            i
            for i in items
            if any(
                t in (i.evidence_quote + " " + i.unmet_need + " " + i.opportunity_theme).lower()
                for t in topics
            )
        ]
        if topic_matched:
            items = topic_matched
            topic_part = " / ".join(topics[:2])

    # Build a clean, human-readable English prefix (no code-style brackets)
    parts = [p for p in (star_part, source_part) if p]
    review_noun = f"{' '.join(parts)} reviews" if parts else "matching reviews"
    qualifiers: list[str] = []
    if cat_part:
        qualifiers.append(f"for {cat_part} services")
    if topic_part:
        qualifiers.append(f"mentioning {topic_part}")

    if parts or qualifiers:
        phrase = f"In {review_noun}" + (f" {' '.join(qualifiers)}" if qualifiers else "") + ", "
        return items, phrase

    return items, ""


def route_question(question: str) -> str | None:
    """Map a single question to one canonical intent ID, 'review_query', or None if off-topic."""
    q = (question or "").strip()
    if not q:
        return None
    q_no_num = re.sub(r"^\d+\.\s*", "", q).strip().lower()
    for qid, label in CANONICAL_QUESTIONS:
        label_no_num = re.sub(r"^\d+\.\s*", "", label).strip().lower()
        if q.lower() == qid.lower() or q.lower() == label.lower() or q_no_num == label_no_num:
            return qid

    if not _DOMAIN_SCOPE_RE.search(q):
        return None

    for qid, pattern in _INTENT_KEYWORDS:
        if pattern.search(q):
            return qid

    # In-scope review question (e.g., "What do Apple reviews say about AC service?")
    return "review_query"


def split_combined_questions(question: str) -> list[str]:
    """Detect if the user asked a combination of 2 questions (split on '?' / ';' / ' and ')."""
    q = (question or "").strip()
    if not q:
        return []

    # Exact canonical question should never be split (several contain 'and', e.g. 'and when?')
    q_no_num = re.sub(r"^\d+\.\s*", "", q).strip().lower()
    for _qid, label in CANONICAL_QUESTIONS:
        label_no_num = re.sub(r"^\d+\.\s*", "", label).strip().lower()
        if q.lower() == label.lower() or q_no_num == label_no_num:
            return [q]

    # Split on '?' followed by another clause, or ';'
    if "?" in q[:-1]:
        parts = [p.strip() + "?" for p in q.split("?") if p.strip()]
        if len(parts) >= 2:
            return parts[:2]

    if ";" in q:
        parts = [p.strip() for p in q.split(";") if p.strip()]
        if len(parts) >= 2:
            return parts[:2]

    # Check if two distinct canonical intents are explicitly joined with " and " or " & " or " + "
    join_split = re.split(r"\s+(?:and|&|\+|also)\s+", q, maxsplit=1, flags=re.I)
    if len(join_split) == 2:
        left, right = join_split[0].strip(), join_split[1].strip()
        if len(left) >= 10 and len(right) >= 10:
            i_left = route_question(left)
            i_right = route_question(right)
            if (
                i_left is not None
                and i_right is not None
                and i_left != i_right
                and i_left != "review_query"
                and i_right != "review_query"
            ):
                return [left, right]

    return [q]


def verify_numbers_in_text(text: str, allowed_numbers: set[str]) -> bool:
    """PRD 4.1 Step 4: verify every number in generated text exists in the computed payload."""
    found = _NUMBER_RE.findall(text)
    for num in found:
        cleaned = num.rstrip("%")
        if cleaned not in allowed_numbers and num not in allowed_numbers:
            return False
    return True


def _pick_verified_quotes(
    items: Sequence[ExtractedInsight],
    max_quotes: int = 3,
) -> list[dict[str, str]]:
    """Return up to 3 verified verbatim quotes with source and star band."""
    verified = [i for i in items if i.quote_verified and i.evidence_quote]
    verified.sort(
        key=lambda i: (
            0 if i.segment_fit == "explicit" else (1 if i.segment_fit == "inferred" else 2),
            -len(i.evidence_quote),
        )
    )
    quotes: list[dict[str, str]] = []
    for i in verified[:max_quotes]:
        band = star_band_for_rating(i.star_rating) if i.star_rating else "unrated"
        quotes.append(
            {
                "item_id": i.item_id,
                "source": f"{i.source_id} ({i.source_name})",
                "star_band": band,
                "quote": i.evidence_quote,
            }
        )
    return quotes


@dataclass(slots=True)
class AskAnswer:
    """Verified Ask answer card payload (PRD 4.1), with optional sub_answers for 2-part questions."""

    intent_id: str
    question: str
    headline: str
    n: int
    ci_low_pct: float | None
    ci_high_pct: float | None
    source_count: int
    confidence_label: str
    anecdotal: bool
    hide_pct: bool
    bars: list[dict[str, Any]]
    quotes: list[dict[str, str]]
    caveat: str
    sub_answers: list[dict[str, Any]] = field(default_factory=list)


def _answer_single(
    question: str,
    consumer: Sequence[ExtractedInsight],
) -> AskAnswer:
    """Compute a verified answer card for a single question (canonical or custom review query)."""
    if is_instahelp_text(question):
        return AskAnswer(
            intent_id="unmapped",
            question=question,
            headline="Excluded by metric scope — quick-service housekeeping (InstaHelp) is excluded from this discovery engine.",
            n=0,
            ci_low_pct=None,
            ci_high_pct=None,
            source_count=0,
            confidence_label="Excluded (InstaHelp)",
            anecdotal=True,
            hide_pct=True,
            bars=[],
            quotes=[],
            caveat="Per the 90-day repeat metric definition, only core-category bookings are analysed. InstaHelp reviews are automatically filtered out.",
        )

    intent = route_question(question)

    if intent is None:
        listed = "; ".join(label for _, label in CANONICAL_QUESTIONS)
        return AskAnswer(
            intent_id="unmapped",
            question=question,
            headline="Out of scope — this engine only answers questions from the Urban Company home-services review corpus and 90-day rebooking use case.",
            n=0,
            ci_low_pct=None,
            ci_high_pct=None,
            source_count=0,
            confidence_label="Out of scope",
            anecdotal=True,
            hide_pct=True,
            bars=[],
            quotes=[],
            caveat=f"Ask about customer reviews, categories (AC, cleaning, plumbing, salon), star bands, rebooking barriers, outside-app workarounds, or pick from: {listed}",
        )

    filters = extract_query_filters(question)
    scoped_consumer, scope_prefix = _apply_filters(consumer, filters)

    if intent == "q1_post_booking":
        subset = [i for i in scoped_consumer if i.post_booking_expectation]
        counts = Counter(i.opportunity_theme for i in subset)
        label_map = THEME_LABELS
        headline_tpl = (
            "{scope}post-booking expectations center on {top} ({cnt} of {n} items{pct_part})."
            if scope_prefix
            else "Post-booking expectations center on {top} ({cnt} of {n} items{pct_part})."
        )
        caveat = "App store reviews skew toward acute expectations; silent satisfied customers rarely write post-booking expectations unless interviewed."
    elif intent == "q2_decide_when":
        subset = [i for i in scoped_consumer if i.trigger != "unknown"]
        counts = Counter(i.trigger for i in subset)
        label_map = {}
        headline_tpl = (
            "{scope}the most common booking trigger is {top} ({cnt} of {n} items{pct_part})."
            if scope_prefix
            else "Among items stating a trigger, {top} is most common ({cnt} of {n} items{pct_part})."
        )
        caveat = "Most app reviews omit what triggered the booking; natural category need-cycles (>90 days for AC/pest) are not visible in reviews alone."
    elif intent == "q3_who_next":
        subset = [i for i in scoped_consumer if i.who_turned_to != "unknown"]
        counts = Counter(i.who_turned_to for i in subset)
        label_map = {}
        headline_tpl = (
            "{scope}{top} is most frequently cited ({cnt} of {n} items{pct_part})."
            if scope_prefix
            else "When stating who they turned to, {top} appears in {cnt} of {n} items{pct_part}."
        )
        caveat = "App-store datasets over-represent Urban Company users; non-UC threads and user interviews are needed to capture true local-provider share."
    elif intent == "q4_why_rebook_or_not":
        subset = [i for i in scoped_consumer if i.opportunity_theme != "other"]
        counts = Counter(i.opportunity_theme for i in subset)
        label_map = THEME_LABELS
        headline_tpl = (
            "{scope}the leading theme is {top} ({cnt} of {n} items{pct_part})."
            if scope_prefix
            else "The leading rebooking factor is {top} ({cnt} of {n} items{pct_part})."
        )
        caveat = "Prevalence is relative within collected public posts, not population incidence; satisfied non-returners leave fewer explicit traces."
    elif intent == "q5_outside_app":
        subset = [i for i in scoped_consumer if i.who_turned_to not in {"urban_company", "unknown"}]
        counts = Counter(i.who_turned_to for i in subset)
        label_map = {}
        headline_tpl = (
            "{scope}customers most often turn to {top} outside the app ({cnt} of {n} mentions{pct_part})."
            if scope_prefix
            else "Outside the app, customers most often cite {top} ({cnt} of {n} outside-app mentions{pct_part})."
        )
        caveat = "Outside-app workarounds are under-reported in app-store reviews; user interviews are essential to close this gap."
    elif intent == "q6_returners_vs_not":
        subset = [i for i in scoped_consumer if i.outcome in {"returned", "did_not_return", "churned_bad_experience", "went_local"}]
        counts = Counter(i.outcome for i in subset)
        label_map = {}
        headline_tpl = (
            "{scope}{top} accounts for {cnt} of {n} items with an outcome signal{pct_part}."
            if scope_prefix
            else "Among items with an outcome signal, {top} accounts for {cnt} of {n} items{pct_part}."
        )
        caveat = "This shows association in public posts, not causal proof of 90-day retention. Validate with interviews comparing returners vs. non-returners."
    elif intent == "q7_group_diffs":
        subset = [i for i in scoped_consumer if i.service_category != "other"]
        counts = Counter(i.service_category for i in subset)
        label_map = {}
        headline_tpl = (
            "{scope}{top} has the largest share ({cnt} of {n} items{pct_part})."
            if scope_prefix
            else "Across named categories, {top} has the largest share ({cnt} of {n} items{pct_part}) — open Compare groups for full cuts."
        )
        caveat = "City and household_type are often omitted in app reviews; groups with n < 30 are flagged Anecdotal."
    elif intent == "q8_unmet_needs":
        subset = [i for i in scoped_consumer if i.opportunity_theme not in {"other", "price_discount_out_of_scope"}]
        counts = Counter(i.opportunity_theme for i in subset)
        label_map = THEME_LABELS
        headline_tpl = (
            "{scope}the top addressable customer-side unmet need is {top} ({cnt} of {n} items{pct_part})."
            if scope_prefix
            else "The top addressable customer-side unmet need is {top} ({cnt} of {n} items{pct_part})."
        )
        caveat = "Price/discount/fee themes are excluded from addressable unmet needs (scored 0) per customer-side-only constraint."
    else:  # flexible 'review_query'
        subset = list(scoped_consumer)
        counts = Counter(i.opportunity_theme for i in subset)
        label_map = THEME_LABELS
        headline_tpl = (
            "{scope}{top} is the leading theme ({cnt} of {n} items{pct_part})."
            if scope_prefix
            else "{top} is the leading theme across matching reviews ({cnt} of {n} items{pct_part})."
        )
        caveat = "Filtered directly from collected public reviews; counts reflect relative prevalence inside this corpus, not total Urban Company population."

    n = len(subset)
    anecdotal = n < 30
    hide_pct = n < 10
    source_count = len({i.source_id for i in subset})

    if n == 0:
        return AskAnswer(
            intent_id=intent,
            question=question,
            headline=f"{scope_prefix}No matching items found in the current corpus for that specific slice.",
            n=0,
            ci_low_pct=None,
            ci_high_pct=None,
            source_count=0,
            confidence_label="Insufficient data (n=0)",
            anecdotal=True,
            hide_pct=True,
            bars=[],
            quotes=[],
            caveat=caveat,
        )

    top_key, top_cnt = counts.most_common(1)[0]
    ci_low, ci_high = wilson_ci(top_cnt, n)
    top_share = round(top_cnt / n * 100.0, 1)
    pct_part = "" if hide_pct else f", {top_share}%"
    top_display = label_map.get(top_key, top_key.replace("_", " "))

    bars: list[dict[str, Any]] = []
    for k, cnt in counts.most_common(6):
        lo, hi = wilson_ci(cnt, n)
        bars.append(
            {
                "label": label_map.get(k, k),
                "count": cnt,
                "share_pct": None if hide_pct else round(cnt / n * 100.0, 1),
                "ci_low_pct": None if hide_pct else lo,
                "ci_high_pct": None if hide_pct else hi,
            }
        )

    if hide_pct:
        conf_label = "Anecdotal (n < 10; counts only)"
    elif anecdotal:
        conf_label = "Anecdotal (n < 30)"
    elif source_count >= 2:
        conf_label = "Moderate-High (multi-source)"
    else:
        conf_label = "Moderate (single-source)"

    return AskAnswer(
        intent_id=intent,
        question=question,
        headline=headline_tpl.format(scope=scope_prefix, top=top_display, cnt=top_cnt, n=n, pct_part=pct_part),
        n=n,
        ci_low_pct=None if hide_pct else ci_low,
        ci_high_pct=None if hide_pct else ci_high,
        source_count=source_count,
        confidence_label=conf_label,
        anecdotal=anecdotal,
        hide_pct=hide_pct,
        bars=bars,
        quotes=_pick_verified_quotes(subset, max_quotes=3),
        caveat=caveat,
    )


def answer_question(
    question: str,
    insights: Sequence[ExtractedInsight],
    corpus_text_by_id: dict[str, str] | None = None,
) -> AskAnswer:
    """Deterministically answer a single review question OR a combination of 2 questions (excluding InstaHelp)."""
    consumer, _ = filter_core_consumer(insights, corpus_text_by_id)
    parts = split_combined_questions(question)

    if len(parts) <= 1:
        return _answer_single(question, consumer)

    # Evaluate both sub-questions independently; keep valid in-scope sub-answers
    sub_results = [_answer_single(p, consumer) for p in parts[:2]]
    valid_subs = [s for s in sub_results if s.intent_id != "unmapped"]
    if not valid_subs:
        return sub_results[0]
    if len(valid_subs) == 1:
        return valid_subs[0]

    first, second = valid_subs[0], valid_subs[1]
    return AskAnswer(
        intent_id="combined",
        question=question,
        headline=f"Combined answer (2 parts): (1) {first.headline} (2) {second.headline}",
        n=first.n + second.n,
        ci_low_pct=first.ci_low_pct,
        ci_high_pct=first.ci_high_pct,
        source_count=max(first.source_count, second.source_count),
        confidence_label="Combined (2 verified queries)",
        anecdotal=first.anecdotal or second.anecdotal,
        hide_pct=first.hide_pct and second.hide_pct,
        bars=first.bars,
        quotes=first.quotes,
        caveat=f"Part 1 caveat: {first.caveat} | Part 2 caveat: {second.caveat}",
        sub_answers=[asdict(first), asdict(second)],
    )
