"""PRD v2 Extraction Pipeline: Baseline (offline) + Gemini / Groq LLM extractors with quote verification."""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable, Sequence

from dotenv import load_dotenv

from collector.dedupe import load_corpus
from collector.models import CorpusItem
from discovery.schema import (
    DISCOVERY_CHANNELS,
    EXTRACTION_COLUMNS,
    HOUSEHOLD_TYPES,
    OPPORTUNITY_THEMES,
    OUTCOME_VALUES,
    PROMPT_VERSION,
    SEGMENT_FIT_VALUES,
    SERVICE_CATEGORIES,
    TRIGGER_VALUES,
    WHO_TURNED_TO_VALUES,
    ExtractedInsight,
    coerce_enum,
    extract_verbatim_snippet,
    verify_verbatim_quote,
)

logger = logging.getLogger(__name__)

# ---- Keyword patterns for transparent offline baseline extraction ----

_CATEGORY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ac_appliance", re.compile(r"\b(ac|air\s*conditioner|fridge|refrigerator|washing\s*machine|microwave|geyser|ro\s*water|water\s*purifier|appliance|chimney|gas\s*fill)\b", re.I)),
    ("deep_cleaning", re.compile(r"\b(deep\s*clean\w*|bathroom\s*clean\w*|kitchen\s*clean\w*|sofa\s*clean\w*|house\s*clean\w*|flat\s*clean\w*|home\s*clean\w*|cleaning|sanitiz\w*)\b", re.I)),
    ("plumbing_electrical", re.compile(r"\b(plumb\w*|tap|leak\w*|pipe\w*|electrician|switch\w*|fan|wiring|socket|drain\w*|flush|sink)\b", re.I)),
    ("salon_grooming", re.compile(r"\b(salon|haircut|waxing|facial|manicure|pedicure|massage|spa|grooming|beautician|beard|trim)\b", re.I)),
    ("pest_control", re.compile(r"\b(pest|cockroach\w*|termite\w*|bed\s*bug\w*|ant|mosquito\w*)\b", re.I)),
    ("painting_carpentry", re.compile(r"\b(paint\w*|carpenter|furniture|drill\w*|shelf|door|lock|hinge|wardrobe)\b", re.I)),
]

_EXPLICIT_SEGMENT_RE = re.compile(
    r"\b(pg|hostel|bachelor\w*|flatmate\w*|roommate\w*|student\w*|first\s*job|landlord|broker|new\s*city|working\s*professional\w*|living\s*alone|rented\s*flat|shared\s*flat|1bhk|office\s*hours|wfh)\b",
    re.I,
)
_INFERRED_SEGMENT_RE = re.compile(
    r"\b(weekend|busy|office|work\s*from\s*home|solo|flat|apartment|rent\w*|shifting|move[\s-]?in|move[\s-]?out|bangalore|bengaluru|mumbai|pune|hyderabad|gurgaon|gurugram|noida|delhi|chennai)\b",
    re.I,
)
_FAMILY_RE = re.compile(r"\b(parents|mother|mom|father|dad|wife|husband|kids|children|in[\s-]?laws|family\s*home|my\s*family|elderly)\b", re.I)

_HOUSEHOLD_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("pg_hostel", re.compile(r"\b(pg|paying\s*guest|hostel|dorm)\b", re.I)),
    ("shared_flat", re.compile(r"\b(flatmate\w*|roommate\w*|shared\s*flat|bachelor\s*flat|bachelors)\b", re.I)),
    ("rented_solo", re.compile(r"\b(living\s*alone|1bhk|1rk|studio\s*flat|rented\s*flat|landlord|broker)\b", re.I)),
    ("with_family", _FAMILY_RE),
]

_CHANNEL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("friend_flatmate_referral", re.compile(r"\b(friend|colleague|flatmate|roommate|recommended|suggested\s*by|word\s*of\s*mouth)\b", re.I)),
    ("landlord_broker", re.compile(r"\b(landlord|broker|owner|society\s*group|whatsapp\s*group)\b", re.I)),
    ("social_ad", re.compile(r"\b(instagram|youtube|reel|ad|advertisement|influencer)\b", re.I)),
    ("repeat_habit", re.compile(r"\b(regular\s*user|always\s*use|years\s*now|since\s*urbanclap|old\s*customer)\b", re.I)),
    ("app_store_search", re.compile(r"\b(downloaded|play\s*store|app\s*store|searched\s*online|google)\b", re.I)),
]

_WHO_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("local_technician", re.compile(r"\b(local\s*(plumber|electrician|technician|guy|shop|vendor|ac\s*guy)|nearby\s*shop|offline\s*technician|outside\s*technician|went\s*local)\b", re.I)),
    ("maid_or_cook", re.compile(r"\b(maid|househelp|house\s*help|bai|didi|cook|domestic\s*help)\b", re.I)),
    ("landlord_broker_society", re.compile(r"\b(landlord|owner|broker|society\s*(plumber|electrician|maintenance|office)|mygate|nobrokerhood|adda|watchman|guard)\b", re.I)),
    ("whatsapp_neighbours_friends", re.compile(r"\b(whatsapp|neighbour|neighbor|friend|colleague|flatmate|society\s*group)\b", re.I)),
    ("competitor_app", re.compile(r"\b(nobroker|snabbit|pronto|yes\s*madam|justdial|sulekha|housejoy|bro4u|zepto|blinkit)\b", re.I)),
    ("diy_or_avoided", re.compile(r"\b(did\s*it\s*myself|diy|youtube\s*tutorial|postponed|avoid\w*|ignored)\b", re.I)),
]

_TRIGGER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("move_in_out", re.compile(r"\b(shift\w*|move[\s-]?in|move[\s-]?out|new\s*flat|vacating|handover)\b", re.I)),
    ("seasonal", re.compile(r"\b(summer|monsoon|winter|diwali|festival|holi|heat)\b", re.I)),
    ("breakdown_urgent", re.compile(r"\b(broken|stopped\s*working|not\s*cooling|leak\w*|urgent|emergency|burst|short\s*circuit|clogged)\b", re.I)),
    ("routine_planned", re.compile(r"\b(monthly|every\s*month|regular|routine|maintenance|scheduled|quarterly)\b", re.I)),
    ("first_time_trial", re.compile(r"\b(first\s*time|tried\s*for\s*the\s*first|new\s*user)\b", re.I)),
]

_PRICE_DISCOUNT_OOS_RE = re.compile(
    r"\b(too\s*expensive|overpriced|very\s*costly|high\s*prices?|cheaper\s*(locally|outside|apps?)|rates?\s*are\s*high|coupon|discount|membership|plus\s*membership|convenience\s*fee|platform\s*fee)\b",
    re.I,
)

_THEME_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("price_discount_out_of_scope", _PRICE_DISCOUNT_OOS_RE),
    ("coordination_and_slot_friction", re.compile(r"\b(reschedul\w*|cancel\w*|late|delay\w*|slot\w*|no[\s-]?show|time\s*slot|didn'?t\s*arrive|never\s*came|waiting|weekend|schedule\w*|timing|punctual|on\s*time)\b", re.I)),
    ("upfront_scope_and_addon_clarity", re.compile(r"\b(hidden\s*charge\w*|extra\s*charge\w*|spare\s*part\w*|quote\w*|estimate\w*|visiting\s*charge\w*|inspection\s*fee|upsell\w*|not\s*included|inclusions?|understand\s*some\s*services|penalty)\b", re.I)),
    ("post_service_support_and_warranty_friction", re.compile(r"\b(customer\s*(care|support|service)|refund\w*|warranty|revisit|redo|helpline|chat\s*support|no\s*response|bot|complaint\w*|unresolved|follow[\s-]?up)\b", re.I)),
    ("quality_and_rebooking_anxiety", re.compile(r"\b(untrained|rude|unprofessional|poor\s*quality|bad\s*service|damage\w*|broke\w*|dirty|incomplete|same\s*professional|different\s*person|hit\s*or\s*miss|inconsistent|trust|reliable|skilled|professional|detiorated|deteriorated)\b", re.I)),
    ("local_trust_and_habit_default", re.compile(r"\b(local\s*(plumber|electrician|technician|guy)|house\s*help|maid|landlord|society\s*group|went\s*local|neighbour)\b", re.I)),
    ("move_in_seasonal_episodic_only", re.compile(r"\b(shift\w*|move[\s-]?in|move[\s-]?out|summer|monsoon|diwali|festival|once\s*a\s*year|only\s*when|occasionally|rarely)\b", re.I)),
    ("single_category_mental_model", re.compile(r"\b(only\s*use\s*for|only\s*book\w*|only\s*tried|didn'?t\s*know|other\s*services|just\s*for\s*(ac|salon|cleaning)|limited)\b", re.I)),
    ("post_service_memory_gap", re.compile(r"\b(forgot|forget|remind\w*|next\s*time|maintenance|regular|routine|repeat|book\s*again|rebook\w*|months\s*ago)\b", re.I)),
]

_RETURNED_RE = re.compile(r"\b(regular|always\s*book|multiple\s*times|again\s*and\s*again|loyal|every\s*month|book\s*again|will\s*rebook|repeat|years)\b", re.I)
_CHURNED_RE = re.compile(r"\b(never\s*(again|booking|use)|uninstall|delet(ed|ing)\s*app|worst|pathetic|horrible|scam|cheat|fraud|never\s*recommend|stopped\s*using)\b", re.I)

_THEME_UNMET_NEED: dict[str, tuple[str, str]] = {
    "post_service_memory_gap": (
        "Clear post-service care summary and timely maintenance cue",
        "Customers finish a booking and move on with their week with no lightweight reminder of when their next home need is due.",
    ),
    "single_category_mental_model": (
        "Relevant awareness of adjacent home services without spam",
        "Customers anchor Urban Company to a single category (e.g. AC or salon) and default to ad-hoc workarounds for other flat needs.",
    ),
    "coordination_and_slot_friction": (
        "Reliable arrival windows that fit busy office/WFH schedules",
        "Young working professionals cannot absorb unpredictable arrivals, last-minute cancellations, or scarce weekend slots.",
    ),
    "upfront_scope_and_addon_clarity": (
        "Upfront itemized scope and add-on clarity before arrival",
        "Uncertainty around what is included vs. spare-part/add-on quotes makes customers hesitate before booking again.",
    ),
    "quality_and_rebooking_anxiety": (
        "Predictable quality and ability to rebook a trusted professional",
        "Uncertainty about getting an unknown or inconsistent professional creates rebooking anxiety even after a good first visit.",
    ),
    "move_in_seasonal_episodic_only": (
        "Continuity beyond one-off move-in or peak-season triggers",
        "Usage spikes during flat shifting or summer AC season and drops to zero for the rest of the year.",
    ),
    "post_service_support_and_warranty_friction": (
        "Fast, clear resolution if anything feels off after payment",
        "Friction reaching support after a booking closes erodes trust and prevents repeat bookings across categories.",
    ),
    "local_trust_and_habit_default": (
        "Frictionless trust comparable to a known local/society contact",
        "Customers default to maids, local technicians, or landlord contacts because they feel faster or more familiar for recurring jobs.",
    ),
    "price_discount_out_of_scope": (
        "Lower prices, waived fees, or discounts (Out of Scope)",
        "Out of scope: depends on pricing, discounts, memberships, or partner payout changes.",
    ),
    "other": (
        "Smooth, dependable home service experience",
        "General feedback without a specific repeat-booking barrier articulated.",
    ),
}

_LLM_SYSTEM_PROMPT = """You are a Product Discovery Analyst on Urban Company's Consumer Growth Team.
Analyze public feedback about home services in India to understand why students and early
professionals (23-27, bachelors, PG/hostel/shared-flat/rented-flat residents) do or do not
book another service within 90 days of a completed booking.

CRITICAL RULES:
- Return ONLY a valid JSON object matching the exact allowed enum values.
- `evidence_quote` MUST be an exact verbatim substring copied word-for-word from the input text (8-25 words).
- Any complaint that requires lower prices, coupons, discounts, memberships, or partner-pay changes MUST use `opportunity_theme = "price_discount_out_of_scope"`.

Allowed enums:
- service_category: ac_appliance, deep_cleaning, plumbing_electrical, salon_grooming, pest_control, painting_carpentry, multi_category, investor_context, other
- segment_fit: explicit, inferred, unknown, not_target
- household_type: pg_hostel, shared_flat, rented_solo, with_family, unknown
- discovery_channel: app_store_search, friend_flatmate_referral, landlord_broker, social_ad, repeat_habit, unknown
- who_turned_to: urban_company, local_technician, maid_or_cook, landlord_broker_society, whatsapp_neighbours_friends, diy_or_avoided, competitor_app, unknown
- outcome: returned, did_not_return, churned_bad_experience, went_local, unknown
- trigger: breakdown_urgent, move_in_out, seasonal, routine_planned, first_time_trial, unknown
- opportunity_theme: post_service_memory_gap, single_category_mental_model, coordination_and_slot_friction, upfront_scope_and_addon_clarity, quality_and_rebooking_anxiety, move_in_seasonal_episodic_only, post_service_support_and_warranty_friction, local_trust_and_habit_default, price_discount_out_of_scope, other

JSON keys required:
service_category, segment_fit, household_type, discovery_channel, who_turned_to, outcome, trigger,
opportunity_theme, post_booking_expectation, unmet_need, evidence_quote, confidence (0.0 to 1.0).
"""


def _rating_int(star_rating: str) -> int | None:
    try:
        val = int(float(star_rating))
        return val if 1 <= val <= 5 else None
    except (TypeError, ValueError):
        return None


def extract_item_baseline(item: CorpusItem) -> ExtractedInsight:
    """Deterministic, transparent offline v2 extractor with guaranteed verbatim quote check."""
    text = item.text
    rating = _rating_int(item.star_rating)
    quote = extract_verbatim_snippet(text, max_words=22)
    q_verified = verify_verbatim_quote(quote, text)

    if item.source_id == "S07" or item.item_type == "document_chunk":
        return ExtractedInsight(
            item_id=item.id,
            source_id=item.source_id,
            source_name=item.source_name,
            date=item.date,
            city_hint=item.city_hint,
            star_rating=item.star_rating,
            uc_mentioned=item.uc_mentioned,
            service_category="investor_context",
            segment_fit="not_target",
            household_type="unknown",
            discovery_channel="unknown",
            who_turned_to="urban_company",
            outcome="unknown",
            trigger="unknown",
            opportunity_theme="other",
            post_booking_expectation="Company-level repeat & category disclosure",
            unmet_need="Official investor context on repeat-customer NTV and category mix.",
            evidence_quote=quote,
            quote_verified=q_verified,
            confidence=0.90,
            extractor_provider="baseline",
            prompt_version=PROMPT_VERSION,
        )

    matched_cats = [cat for cat, pat in _CATEGORY_PATTERNS if pat.search(text)]
    if len(matched_cats) >= 2:
        service_category = "multi_category"
    elif len(matched_cats) == 1:
        service_category = matched_cats[0]
    else:
        service_category = "other"

    household_type = "unknown"
    for hh, pat in _HOUSEHOLD_PATTERNS:
        if pat.search(text):
            household_type = hh
            break

    if _EXPLICIT_SEGMENT_RE.search(text):
        segment_fit = "explicit"
    elif household_type == "with_family":
        segment_fit = "not_target"
    elif _INFERRED_SEGMENT_RE.search(text):
        segment_fit = "inferred"
    else:
        segment_fit = "unknown"

    discovery_channel = "unknown"
    for ch, pat in _CHANNEL_PATTERNS:
        if pat.search(text):
            discovery_channel = ch
            break

    who_turned_to = "urban_company" if item.uc_mentioned or item.source_id in {"S01", "S02"} else "unknown"
    went_outside = False
    for who, pat in _WHO_PATTERNS:
        if pat.search(text):
            who_turned_to = who
            went_outside = True
            break

    trigger = "unknown"
    for trig, pat in _TRIGGER_PATTERNS:
        if pat.search(text):
            trigger = trig
            break

    opportunity_theme = "other"
    for theme, pat in _THEME_PATTERNS:
        if pat.search(text):
            opportunity_theme = theme
            break

    # Outcome determination
    if went_outside and who_turned_to in {"local_technician", "maid_or_cook", "landlord_broker_society", "whatsapp_neighbours_friends"}:
        outcome = "went_local"
    elif _CHURNED_RE.search(text) or (rating is not None and rating <= 2):
        outcome = "churned_bad_experience"
    elif _RETURNED_RE.search(text) and (rating is None or rating >= 4):
        outcome = "returned"
    elif rating is not None and rating >= 4:
        outcome = "did_not_return"
    else:
        outcome = "unknown"

    # Satisfied 4-5 star reviews with no negative barrier map to memory gap or single-category habit
    if outcome == "did_not_return" and opportunity_theme == "other":
        if service_category in {"ac_appliance", "deep_cleaning", "salon_grooming", "plumbing_electrical"}:
            opportunity_theme = "single_category_mental_model"
        else:
            opportunity_theme = "post_service_memory_gap"

    expectation, unmet_need = _THEME_UNMET_NEED[opportunity_theme]
    confidence = 0.80 if opportunity_theme != "other" else 0.55

    return ExtractedInsight(
        item_id=item.id,
        source_id=item.source_id,
        source_name=item.source_name,
        date=item.date,
        city_hint=item.city_hint,
        star_rating=item.star_rating,
        uc_mentioned=item.uc_mentioned,
        service_category=service_category,
        segment_fit=segment_fit,
        household_type=household_type,
        discovery_channel=discovery_channel,
        who_turned_to=who_turned_to,
        outcome=outcome,
        trigger=trigger,
        opportunity_theme=opportunity_theme,
        post_booking_expectation=expectation,
        unmet_need=unmet_need,
        evidence_quote=quote,
        quote_verified=q_verified,
        confidence=confidence,
        extractor_provider="baseline",
        prompt_version=PROMPT_VERSION,
    )


def _parse_llm_json(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _insight_from_llm_payload(
    item: CorpusItem,
    data: dict[str, Any],
    provider: str,
) -> ExtractedInsight:
    try:
        conf = float(data.get("confidence", 0.75))
    except (TypeError, ValueError):
        conf = 0.75

    raw_quote = str(data.get("evidence_quote") or "").strip()
    quote_verified = verify_verbatim_quote(raw_quote, item.text)

    return ExtractedInsight(
        item_id=item.id,
        source_id=item.source_id,
        source_name=item.source_name,
        date=item.date,
        city_hint=item.city_hint,
        star_rating=item.star_rating,
        uc_mentioned=item.uc_mentioned,
        service_category=coerce_enum(data.get("service_category"), SERVICE_CATEGORIES, "other"),
        segment_fit=coerce_enum(data.get("segment_fit"), SEGMENT_FIT_VALUES, "unknown"),
        household_type=coerce_enum(data.get("household_type"), HOUSEHOLD_TYPES, "unknown"),
        discovery_channel=coerce_enum(data.get("discovery_channel"), DISCOVERY_CHANNELS, "unknown"),
        who_turned_to=coerce_enum(data.get("who_turned_to"), WHO_TURNED_TO_VALUES, "unknown"),
        outcome=coerce_enum(data.get("outcome"), OUTCOME_VALUES, "unknown"),
        trigger=coerce_enum(data.get("trigger"), TRIGGER_VALUES, "unknown"),
        opportunity_theme=coerce_enum(data.get("opportunity_theme"), OPPORTUNITY_THEMES, "other"),
        post_booking_expectation=str(data.get("post_booking_expectation") or "").strip()[:180],
        unmet_need=str(data.get("unmet_need") or "").strip()[:260],
        evidence_quote=raw_quote[:220] if quote_verified else "",
        quote_verified=quote_verified,
        confidence=max(0.0, min(1.0, conf)),
        extractor_provider=provider,
        prompt_version=PROMPT_VERSION,
    )


def _call_gemini(
    item: CorpusItem,
    api_key: str,
    model_name: str = "gemini-flash-lite-latest",
) -> ExtractedInsight:
    import requests

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model_name}:generateContent"
    )
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    prompt = (
        f"{_LLM_SYSTEM_PROMPT}\n\n"
        f"Metadata: source={item.source_id} ({item.source_name}), star_rating={item.star_rating or 'unrated'}, "
        f"city_hint={item.city_hint or 'unknown'}, uc_mentioned={item.uc_mentioned}\n"
        f"Text:\n{item.text[:1800]}"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    # Retry up to 2 times on transient 429/5xx, plus 1 retry if quote fails verbatim verification
    last_insight: ExtractedInsight | None = None
    for quote_attempt in range(2):
        resp = None
        for attempt in range(3):
            resp = requests.post(url, headers=headers, json=payload, timeout=30)
            if resp.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                time.sleep(2.0 * (2**attempt))
                continue
            resp.raise_for_status()
            break

        assert resp is not None
        body = resp.json()
        text = (
            body.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "{}")
        )
        data = _parse_llm_json(text)
        last_insight = _insight_from_llm_payload(item, data, provider=f"gemini:{model_name}")
        if last_insight.quote_verified:
            return last_insight
        if quote_attempt == 0:
            payload["contents"][0]["parts"][0]["text"] += (
                "\nREMINDER: evidence_quote MUST be copied character-for-character from Text."
            )

    assert last_insight is not None
    return last_insight


def _call_groq(item: CorpusItem, api_key: str, model_name: str = "llama-3.3-70b-versatile") -> ExtractedInsight:
    from groq import Groq

    client = Groq(api_key=api_key)
    user_msg = (
        f"Metadata: source={item.source_id} ({item.source_name}), star_rating={item.star_rating or 'unrated'}, "
        f"city_hint={item.city_hint or 'unknown'}, uc_mentioned={item.uc_mentioned}\n"
        f"Text:\n{item.text[:1800]}"
    )
    resp = client.chat.completions.create(
        model=model_name,
        temperature=0.1,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _LLM_SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
    )
    content = resp.choices[0].message.content or "{}"
    data = _parse_llm_json(content)
    return _insight_from_llm_payload(item, data, provider=f"groq:{model_name}")


def extract_single_item(
    item: CorpusItem,
    *,
    provider: str = "auto",
) -> ExtractedInsight:
    """Extract structured v2 insight for one item using auto (Gemini -> Groq -> baseline) or chosen provider."""
    # Investor PDF chunks (S07) are macro disclosures, not consumer reviews — handle deterministically.
    if item.source_id == "S07" or item.item_type == "document_chunk":
        return extract_item_baseline(item)

    load_dotenv()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()

    chosen = provider.lower().strip()
    if chosen == "auto":
        if gemini_key:
            chosen = "gemini"
        elif groq_key:
            chosen = "groq"
        else:
            chosen = "baseline"

    if chosen == "gemini":
        if not gemini_key:
            raise RuntimeError("GEMINI_API_KEY is not set in environment / .env")
        return _call_gemini(item, gemini_key)

    if chosen == "groq":
        if not groq_key:
            raise RuntimeError("GROQ_API_KEY is not set in environment / .env")
        return _call_groq(item, groq_key)

    return extract_item_baseline(item)


def load_extractions(path: str | Path) -> list[ExtractedInsight]:
    """Load existing Stage 2 extractions from CSV."""
    csv_path = Path(path)
    if not csv_path.exists():
        return []
    rows: list[ExtractedInsight] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("item_id"):
                rows.append(ExtractedInsight.from_csv_row(row))
    return rows


def save_extractions(items: Iterable[ExtractedInsight], path: str | Path) -> None:
    """Write Stage 2 extractions to CSV."""
    csv_path = Path(path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=EXTRACTION_COLUMNS)
        writer.writeheader()
        for item in items:
            writer.writerow(item.to_csv_row())


def run_extraction_pipeline(
    *,
    corpus_path: str | Path = "corpus.csv",
    output_path: str | Path = "extracted_insights.csv",
    provider: str = "baseline",
    limit: int | None = None,
    resume: bool = True,
    delay_seconds: float = 0.2,
    max_workers: int = 5,
) -> list[ExtractedInsight]:
    """Run Stage 2 v2 extraction across corpus.csv with checkpoint/resume support."""
    corpus = load_corpus(corpus_path)
    existing = load_extractions(output_path) if resume else []
    done_ids = {e.item_id for e in existing}

    pending: Sequence[CorpusItem] = [c for c in corpus if c.id not in done_ids]
    if limit is not None:
        pending = pending[:limit]

    results = list(existing)

    def _safe_extract(item: CorpusItem) -> ExtractedInsight:
        try:
            return extract_single_item(item, provider=provider)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "LLM extraction failed for %s (%s); falling back to baseline.",
                item.id,
                type(exc).__name__,
            )
            return extract_item_baseline(item)

    if provider == "baseline" or max_workers <= 1:
        for idx, item in enumerate(pending):
            results.append(_safe_extract(item))
            if provider != "baseline" and idx + 1 < len(pending) and delay_seconds > 0:
                time.sleep(delay_seconds)
            if (idx + 1) % 50 == 0:
                save_extractions(results, output_path)
    else:
        completed = 0
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_safe_extract, item) for item in pending]
            for fut in as_completed(futures):
                results.append(fut.result())
                completed += 1
                if completed % 50 == 0:
                    save_extractions(results, output_path)
                    logger.info("Checkpoint saved: %d / %d pending items completed", completed, len(pending))

    save_extractions(results, output_path)
    logger.info(
        "Stage 2 v2 extraction complete: processed=%d, total_saved=%d (provider=%s)",
        len(pending),
        len(results),
        provider,
    )
    return results
