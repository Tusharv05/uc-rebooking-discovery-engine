"""Unit tests for PII stripping, normalization, uc_mentioned, and language_hint."""

from collector.normalize import (
    collapse_whitespace,
    detect_language_hint,
    detect_uc_mentioned,
    make_item_id,
    normalize_item,
    strip_pii,
)


class TestStripPII:
    def test_strips_indian_mobile_numbers(self) -> None:
        raw = "Call the plumber on +91 9876543210 or 98765-43211 or 09123456789."
        cleaned = strip_pii(raw)
        assert "9876543210" not in cleaned
        assert "98765-43211" not in cleaned
        assert "09123456789" not in cleaned
        assert cleaned.count("[REDACTED_PHONE]") == 3

    def test_strips_emails_and_handles(self) -> None:
        raw = "Mail rahul.sharma@example.com or ping @urbanhelper and u/bangalore_flatmate."
        cleaned = strip_pii(raw)
        assert "rahul.sharma@example.com" not in cleaned
        assert "@urbanhelper" not in cleaned
        assert "u/bangalore_flatmate" not in cleaned
        assert "[REDACTED_EMAIL]" in cleaned
        assert cleaned.count("[REDACTED_HANDLE]") == 2

    def test_preserves_prices_and_dates(self) -> None:
        raw = "Paid Rs 1500 on 2025-04-12 for AC servicing in my 2BHK flat."
        cleaned = strip_pii(raw)
        assert "1500" in cleaned
        assert "2025-04-12" in cleaned
        assert "[REDACTED" not in cleaned


class TestUcMentioned:
    def test_matches_urban_company_variants(self) -> None:
        assert detect_uc_mentioned("Booked Urban Company for deep cleaning") is True
        assert detect_uc_mentioned("Used urbanclap before shifting flats") is True
        assert detect_uc_mentioned("Urban Clap was cheaper earlier") is True
        assert detect_uc_mentioned("My flatmate uses UC for AC service.") is True
        assert detect_uc_mentioned("(uc) technician arrived on time") is True

    def test_rejects_substrings_and_non_mentions(self) -> None:
        assert detect_uc_mentioned("Good luck finding a plumber in Koramangala") is False
        assert detect_uc_mentioned("The product quality was decent") is False
        assert detect_uc_mentioned("Asked my landlord for a local electrician") is False


class TestLanguageHint:
    def test_english(self) -> None:
        text = "Moved to Bangalore for my first job and booked deep cleaning before moving in."
        assert detect_language_hint(text) == "en"

    def test_hi_devanagari(self) -> None:
        text = "एसी सर्विस के लिए बहुत अच्छा काम किया और समय पर आए।"
        assert detect_language_hint(text) == "hi-devanagari"

    def test_mixed_devanagari_and_english(self) -> None:
        text = "Urban Company AC service बहुत बढ़िया थी in my rented flat."
        assert detect_language_hint(text) == "mixed"

    def test_hi_latin(self) -> None:
        text = "Bhai bahut accha kaam kiya hai lekin paise thode zyada liye yaar."
        assert detect_language_hint(text) == "hi-latin"

    def test_mixed_hinglish_and_english(self) -> None:
        text = "Booked AC cleaning for my shared flat, bhai service was decent lekin pricing felt high."
        assert detect_language_hint(text) == "mixed"


class TestNormalizeItem:
    def test_drops_short_text(self) -> None:
        item = normalize_item(
            source_id="S01",
            source_name="Apple App Store (India)",
            text="Too short!",
            item_type="app_review",
            collection_method="apple_rss",
        )
        assert item is None

    def test_normalizes_and_preserves_original_script(self) -> None:
        raw = "  Urban Company  AC service   बढ़िया   था!  Call 9876543210  "
        item = normalize_item(
            source_id="S01",
            source_name="Apple App Store (India)",
            text=raw,
            item_type="app_review",
            collection_method="apple_rss",
            star_rating=5,
            native_id="rev-101",
            date="2026-01-15",
        )
        assert item is not None
        assert "बढ़िया" in item.text
        assert "9876543210" not in item.text
        assert item.uc_mentioned is True
        assert item.language_hint == "mixed"
        assert item.star_rating == "5"
        assert item.id == make_item_id("S01", "rev-101", item.text)

    def test_idempotent_id_generation(self) -> None:
        id1 = make_item_id("S03", "post_abc", "Sample text")
        id2 = make_item_id("S03", "post_abc", "Different text same native id")
        id3 = make_item_id("S03", None, "Hello   World!")
        id4 = make_item_id("S03", None, "hello world")
        assert id1 == id2
        assert id3 == id4
        assert collapse_whitespace("a \n\t b") == "a b"
