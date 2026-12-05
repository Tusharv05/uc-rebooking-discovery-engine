"""PRD v2 structured extraction schema, taxonomies, and quote verification."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

PROMPT_VERSION = "v2.0"

SERVICE_CATEGORIES: tuple[str, ...] = (
    "ac_appliance",
    "deep_cleaning",
    "plumbing_electrical",
    "salon_grooming",
    "pest_control",
    "painting_carpentry",
    "multi_category",
    "investor_context",
    "other",
)

SEGMENT_FIT_VALUES: tuple[str, ...] = (
    "explicit",
    "inferred",
    "unknown",
    "not_target",
)

HOUSEHOLD_TYPES: tuple[str, ...] = (
    "pg_hostel",
    "shared_flat",
    "rented_solo",
    "with_family",
    "unknown",
)

DISCOVERY_CHANNELS: tuple[str, ...] = (
    "app_store_search",
    "friend_flatmate_referral",
    "landlord_broker",
    "social_ad",
    "repeat_habit",
    "unknown",
)

WHO_TURNED_TO_VALUES: tuple[str, ...] = (
    "urban_company",
    "local_technician",
    "maid_or_cook",
    "landlord_broker_society",
    "whatsapp_neighbours_friends",
    "diy_or_avoided",
    "competitor_app",
    "unknown",
)

OUTCOME_VALUES: tuple[str, ...] = (
    "returned",
    "did_not_return",
    "churned_bad_experience",
    "went_local",
    "unknown",
)

TRIGGER_VALUES: tuple[str, ...] = (
    "breakdown_urgent",
    "move_in_out",
    "seasonal",
    "routine_planned",
    "first_time_trial",
    "unknown",
)

OPPORTUNITY_THEMES: tuple[str, ...] = (
    "post_service_memory_gap",
    "single_category_mental_model",
    "coordination_and_slot_friction",
    "upfront_scope_and_addon_clarity",
    "quality_and_rebooking_anxiety",
    "move_in_seasonal_episodic_only",
    "post_service_support_and_warranty_friction",
    "local_trust_and_habit_default",
    "price_discount_out_of_scope",
    "other",
)

THEME_DEFINITIONS: dict[str, tuple[str, str]] = {
    "post_service_memory_gap": (
        "Post-Service Memory Gap",
        "Customer completes a booking happily and moves on with their week with no cue or timeline for the next home need.",
    ),
    "single_category_mental_model": (
        "Unsure if Urban Company covers other home problems",
        "Customer anchors Urban Company to one service (e.g. AC or salon) and does not realize or cannot easily see whether it solves other home problems.",
    ),
    "coordination_and_slot_friction": (
        "Schedule & Slot Coordination Friction",
        "Busy office/WFH schedules clash with slot scarcity, reschedules, late arrivals, or flatmate/landlord coordination.",
    ),
    "upfront_scope_and_addon_clarity": (
        "Upfront Scope & Add-On Clarity",
        "Uncertainty around what is included in a service vs. add-on/spare-part quotes creates hesitation (solvable via clarity, not price cuts).",
    ),
    "quality_and_rebooking_anxiety": (
        "Professional Consistency & Rebook Anxiety",
        "Inconsistent execution or inability to rebook the same trusted technician makes repeat booking feel risky.",
    ),
    "move_in_seasonal_episodic_only": (
        "Episodic Move-In / Seasonal-Only Usage",
        "Usage spikes only during flat shifting or peak summer AC season, leaving long gaps beyond 90 days.",
    ),
    "post_service_support_and_warranty_friction": (
        "Post-Booking Support & Follow-Up Friction",
        "Difficulty resolving post-service issues or follow-ups erodes trust for future bookings.",
    ),
    "local_trust_and_habit_default": (
        "Local & Househelp Habit Default",
        "Customer defaults to a regular maid, local technician, landlord contact, or society WhatsApp group instead of opening the app.",
    ),
    "price_discount_out_of_scope": (
        "Price / Discount / Fee Complaints (Out of Scope)",
        "Complaints requiring lower prices, coupons, memberships, or partner-payout changes — explicitly out of scope.",
    ),
    "other": (
        "Other / General Feedback",
        "General praise, app bugs, or feedback without a specific repeat-booking barrier.",
    ),
}

THEME_LABELS: dict[str, str] = {k: v[0] for k, v in THEME_DEFINITIONS.items()}

EXTRACTION_COLUMNS: tuple[str, ...] = (
    "item_id",
    "source_id",
    "source_name",
    "date",
    "city_hint",
    "star_rating",
    "uc_mentioned",
    "service_category",
    "segment_fit",
    "household_type",
    "discovery_channel",
    "who_turned_to",
    "outcome",
    "trigger",
    "opportunity_theme",
    "post_booking_expectation",
    "unmet_need",
    "evidence_quote",
    "quote_verified",
    "confidence",
    "extractor_provider",
    "prompt_version",
)

_WS_RE = re.compile(r"\s+")
INSTAHELP_RE = re.compile(
    r"\b(?:insta[\s-]*(?:help|maid|multiday|pack|service)|instant\s*help|multiday\s*(?:pack|service)|daily\s*maid|house\s*help\s*service|uc\s*maid)\b",
    re.I,
)


def is_instahelp_text(text: str) -> bool:
    """Return True if text refers to InstaHelp (quick-service housekeeping, excluded from metric)."""
    return bool(INSTAHELP_RE.search(text or ""))


def coerce_enum(value: Any, allowed: tuple[str, ...], default: str) -> str:
    """Coerce raw LLM or rule output to a valid taxonomy enum value."""
    cleaned = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return cleaned if cleaned in allowed else default


def verify_verbatim_quote(quote: str, source_text: str) -> bool:
    """Return True if quote (ignoring extra whitespace/trailing ellipsis) is a verbatim substring of source_text."""
    q = _WS_RE.sub(" ", (quote or "").strip().strip('"').strip("'"))
    if q.endswith("..."):
        q = q[:-3].strip()
    if len(q) < 8:
        return False
    src = _WS_RE.sub(" ", (source_text or "").strip())
    return q.lower() in src.lower()


def extract_verbatim_snippet(source_text: str, max_words: int = 22) -> str:
    """Return a guaranteed verbatim prefix snippet from source_text."""
    cleaned = _WS_RE.sub(" ", (source_text or "").strip())
    words = cleaned.split(" ")
    return " ".join(words[:max_words])


@dataclass(slots=True)
class ExtractedInsight:
    """PRD v2 structured extraction linked 1-to-1 with a corpus item."""

    item_id: str
    source_id: str
    source_name: str
    date: str
    city_hint: str
    star_rating: str
    uc_mentioned: bool
    service_category: str
    segment_fit: str
    household_type: str
    discovery_channel: str
    who_turned_to: str
    outcome: str
    trigger: str
    opportunity_theme: str
    post_booking_expectation: str
    unmet_need: str
    evidence_quote: str
    quote_verified: bool
    confidence: float
    extractor_provider: str
    prompt_version: str = PROMPT_VERSION

    def to_csv_row(self) -> dict[str, Any]:
        """Serialize to dict matching EXTRACTION_COLUMNS."""
        row = asdict(self)
        row["uc_mentioned"] = "true" if self.uc_mentioned else "false"
        row["quote_verified"] = "true" if self.quote_verified else "false"
        row["confidence"] = f"{self.confidence:.2f}"
        return row

    def to_json_dict(self) -> dict[str, Any]:
        """Serialize to JSON-ready dict for /data/extractions.json."""
        return asdict(self)

    @classmethod
    def from_csv_row(cls, row: dict[str, str]) -> "ExtractedInsight":
        """Deserialize a CSV row dict into an ExtractedInsight."""
        raw_uc = str(row.get("uc_mentioned", "")).strip().lower()
        raw_qv = str(row.get("quote_verified", "")).strip().lower()
        try:
            conf = float(row.get("confidence", "0.5") or 0.5)
        except ValueError:
            conf = 0.5
        return cls(
            item_id=row.get("item_id", "").strip(),
            source_id=row.get("source_id", "").strip(),
            source_name=row.get("source_name", "").strip(),
            date=row.get("date", "").strip(),
            city_hint=row.get("city_hint", "").strip(),
            star_rating=row.get("star_rating", "").strip(),
            uc_mentioned=raw_uc in {"true", "1", "yes"},
            service_category=coerce_enum(row.get("service_category"), SERVICE_CATEGORIES, "other"),
            segment_fit=coerce_enum(row.get("segment_fit"), SEGMENT_FIT_VALUES, "unknown"),
            household_type=coerce_enum(row.get("household_type"), HOUSEHOLD_TYPES, "unknown"),
            discovery_channel=coerce_enum(row.get("discovery_channel"), DISCOVERY_CHANNELS, "unknown"),
            who_turned_to=coerce_enum(row.get("who_turned_to"), WHO_TURNED_TO_VALUES, "unknown"),
            outcome=coerce_enum(row.get("outcome"), OUTCOME_VALUES, "unknown"),
            trigger=coerce_enum(row.get("trigger"), TRIGGER_VALUES, "unknown"),
            opportunity_theme=coerce_enum(row.get("opportunity_theme"), OPPORTUNITY_THEMES, "other"),
            post_booking_expectation=row.get("post_booking_expectation", "").strip(),
            unmet_need=row.get("unmet_need", "").strip(),
            evidence_quote=row.get("evidence_quote", "").strip(),
            quote_verified=raw_qv in {"true", "1", "yes"},
            confidence=max(0.0, min(1.0, conf)),
            extractor_provider=row.get("extractor_provider", "baseline").strip() or "baseline",
            prompt_version=row.get("prompt_version", PROMPT_VERSION).strip() or PROMPT_VERSION,
        )
