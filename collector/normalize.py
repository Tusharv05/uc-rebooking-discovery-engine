"""Text normalization, PII stripping, ID hashing, and language/UC heuristics."""

from __future__ import annotations

import hashlib
import re
from typing import Optional

from collector.models import CorpusItem, utc_now_iso

# Order matters: strip emails before @handles so email domains are not left behind.
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_HANDLE_RE = re.compile(r"(?<!\w)(?:@|/u/|u/)[A-Za-z0-9_.-]{2,30}\b")
_INDIAN_MOBILE_RE = re.compile(
    r"(?<!\w)(?:\+91[\s.-]?|0?91[\s.-]?|0)?[6-9]\d{4}[\s.-]?\d{5}(?!\w)"
)
_FORMATTED_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?|\d{3,4}[\s.-])\d{3,4}[\s.-]\d{3,4}(?!\w)"
)
_WHITESPACE_RE = re.compile(r"\s+")
_SIMILARITY_STRIP_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)

# Standalone "UC", "urban company", "urbanclap", or "urban clap" (case-insensitive).
_UC_MENTION_RE = re.compile(r"\b(?:urban\s*company|urban\s*clap|uc)\b", re.IGNORECASE)

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+")

# High-signal Hinglish (Hindi written in Latin script) tokens common in Indian reviews/Reddit.
_HINGLISH_TOKENS: frozenset[str] = frozenset(
    {
        "aap",
        "abhi",
        "accha",
        "achha",
        "aunty",
        "aur",
        "bahut",
        "bakwas",
        "banda",
        "bekar",
        "bhai",
        "bhaiya",
        "bhaiyya",
        "bhi",
        "bhot",
        "bilkul",
        "bohot",
        "bol",
        "bola",
        "bolte",
        "chahiye",
        "dekho",
        "didi",
        "dost",
        "ek",
        "fir",
        "gaya",
        "gayi",
        "ghar",
        "hai",
        "hain",
        "hota",
        "hum",
        "kaam",
        "kamra",
        "kar",
        "karna",
        "karo",
        "ke",
        "ki",
        "kiya",
        "ko",
        "koi",
        "kuch",
        "kya",
        "lekin",
        "liye",
        "log",
        "mat",
        "mein",
        "mera",
        "meri",
        "milta",
        "nahi",
        "nhi",
        "paisa",
        "paise",
        "phir",
        "raha",
        "rahi",
        "sab",
        "safai",
        "se",
        "suno",
        "theek",
        "thik",
        "toh",
        "tum",
        "wala",
        "wale",
        "wali",
        "yaar",
    }
)


def collapse_whitespace(text: str) -> str:
    """Collapse all whitespace runs into single spaces and trim ends."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def strip_pii(text: str) -> str:
    """Remove emails, @handles / Reddit u/ handles, and phone numbers from text."""
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    cleaned = _HANDLE_RE.sub("[REDACTED_HANDLE]", cleaned)
    cleaned = _INDIAN_MOBILE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _FORMATTED_PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    return collapse_whitespace(cleaned)


def detect_uc_mentioned(text: str) -> bool:
    """Return True if text mentions Urban Company, UrbanClap, or standalone UC."""
    return bool(_UC_MENTION_RE.search(text))


def detect_language_hint(text: str) -> str:
    """Classify text script/language as en, hi-latin, hi-devanagari, or mixed."""
    devanagari_count = len(_DEVANAGARI_RE.findall(text))
    latin_count = len(_LATIN_CHAR_RE.findall(text))

    if devanagari_count > 0:
        total_script = devanagari_count + latin_count
        dev_share = devanagari_count / total_script
        latin_share = latin_count / total_script
        if dev_share >= 0.20 and latin_share >= 0.20:
            return "mixed"
        if devanagari_count >= latin_count:
            return "hi-devanagari"
        return "mixed"

    words = [w.lower() for w in _LATIN_WORD_RE.findall(text)]
    if not words:
        return "en"

    hinglish_hits = sum(1 for w in words if w in _HINGLISH_TOKENS)
    hinglish_ratio = hinglish_hits / len(words)

    if hinglish_hits >= 2 and hinglish_ratio >= 0.35:
        return "hi-latin"
    if hinglish_hits >= 2 and hinglish_ratio >= 0.12:
        return "mixed"
    return "en"


def normalize_for_similarity(text: str) -> str:
    """Normalize text for near-duplicate string similarity comparison."""
    lowered = text.lower()
    stripped = _SIMILARITY_STRIP_RE.sub(" ", lowered)
    return collapse_whitespace(stripped)


def make_item_id(source_id: str, native_id: Optional[str], cleaned_text: str) -> str:
    """Generate a stable, deterministic ID so reruns are idempotent."""
    key_part = native_id.strip() if native_id and native_id.strip() else normalize_for_similarity(cleaned_text)
    payload = f"{source_id.strip()}:{key_part}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def normalize_item(
    *,
    source_id: str,
    source_name: str,
    text: str,
    item_type: str,
    collection_method: str,
    url: str = "",
    date: str = "",
    city_hint: str = "",
    star_rating: str | int | float | None = "",
    native_id: Optional[str] = None,
    min_text_length: int = 20,
    collected_at: Optional[str] = None,
) -> Optional[CorpusItem]:
    """Clean, strip PII, enrich metadata, and return a CorpusItem or None if too short."""
    if not text:
        return None

    cleaned_text = strip_pii(text)
    if len(cleaned_text) < min_text_length:
        return None

    rating_str = "" if star_rating is None else str(star_rating).strip()
    item_id = make_item_id(source_id=source_id, native_id=native_id, cleaned_text=cleaned_text)

    return CorpusItem(
        id=item_id,
        source_id=source_id.strip(),
        source_name=source_name.strip(),
        url=url.strip(),
        date=date.strip(),
        city_hint=city_hint.strip(),
        star_rating=rating_str,
        text=cleaned_text,
        language_hint=detect_language_hint(cleaned_text),
        item_type=item_type.strip(),
        uc_mentioned=detect_uc_mentioned(cleaned_text),
        collection_method=collection_method.strip(),
        collected_at=collected_at or utc_now_iso(),
    )
