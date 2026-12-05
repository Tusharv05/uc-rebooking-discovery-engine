# Stage 1 Review Collector — Urban Company 90-Day Retention Discovery Engine

A local, compliant, PII-free Python collector that gathers public Indian home-services feedback into one deduplicated dataset (`corpus.csv`) with full run and compliance audit trails.

**Target Discovery Segment:** Students and young working professionals (ages ~23–27; bachelors; PG, hostel, shared-flat, and rented-flat residents in Indian metro cities) — studying why they do or do not book another service within 90 days of a completed Urban Company booking.

---

## 1. Setup

Requires **Python 3.11+**.

```powershell
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` to add your Reddit credentials (never commit `.env` to git).

---

## 2. Source Credentials & IDs

### A. Apple App Store (`S01`) — No API key required
1. Search **Urban Company** on the Apple App Store (India) in your browser.
2. Copy the numeric ID at the end of the URL (`.../id<NUMBERS>`, e.g. `1032480595`).
3. Paste it into `sources.apple.app_id` in `config.yaml`.

### B. Google Play Store (`S02`) — No API key required
- Pre-configured with Urban Company's Android package ID `com.urbanclap.urbanclap` (India store, `en`).
- Uses `google-play-scraper` stratified across star ratings 1–5 (with a 50% cap per star band so 1–2 star complaints do not dominate).
- **ToS note:** `google-play-scraper` is an unofficial library reading public non-logged-in reviews. Its ToS risk is documented in `compliance_log.csv`; if it ever breaks or you prefer manual sampling, paste rows into `manual_import.csv` with `source_id = S02`.

### C. Reddit Official API via PRAW (`S03` UC & `S09` Non-UC)
1. Sign in to Reddit and open https://www.reddit.com/prefs/apps.
2. Click **create another app** (or **are you a developer? create an app**).
3. Choose **script**, give it a name (e.g. `uc-retention-research`), and set redirect URI to `http://localhost:8080`.
4. Copy the **client ID** (the string directly under the app name) and **secret** into `.env`:
   ```env
   REDDIT_CLIENT_ID=...
   REDDIT_CLIENT_SECRET=...
   REDDIT_USER_AGENT=DiscoveryEngineCollector/1.0 by /u/your_username
   ```

### D. Manual Sources (`S05`, `S06`, `S08`, `S10`) & Local PDFs (`S07`)
- **Manual CSV:** Add rows to `manual_import.csv` (keeps the exact `corpus.csv` schema; `collection_method` is automatically tagged `manual`).
- **Investor PDFs / Transcripts:** Place downloaded Urban Company shareholder letters or earnings-call PDFs in `data/pdfs/`. Each page is extracted via PyMuPDF and chunked into ~500-word passages (`item_type = document_chunk`).

---

## 3. Running the Collector

Always preview first with `--dry-run` (makes zero API calls):

```powershell
python -m collector run --dry-run
```

Run individual sources or all active sources:

```powershell
# Apple App Store only
python -m collector run --sources apple

# Google Play Store only (stratified 1-5 stars)
python -m collector run --sources google_play

# Reddit UC-related (S03) or Non-UC silent-non-returner proxy (S09)
python -m collector run --sources reddit --mode uc
python -m collector run --sources reddit --mode nonuc
python -m collector run --sources reddit --mode all

# Manual CSV + Investor PDFs
python -m collector run --sources manual pdf

# Full run across all active sources (with optional per-source cap override)
python -m collector run --sources apple google_play reddit manual pdf
python -m collector run --sources google_play reddit --limit 100
```

### Outputs
- `corpus.csv` — Deduplicated, PII-free corpus (reruns are idempotent and add zero duplicates).
- `run_log.csv` — Audit log of every source/query run, counts fetched/kept, and any errors.
- `collection_report.md` — Bias & quality report (star-band split, UC vs non-UC share, monthly distribution, young-professional segment cue counts, failures/skips).
- `compliance_log.csv` — One row per source for your Evidence Log (fill `terms_checked` and `date_checked` by hand as you verify each source).

---

## 4. Running Tests

```powershell
pytest -v
```

All unit tests run 100% offline with mocked API responses (covering PII stripping, normalization, `uc_mentioned`, `language_hint`, exact & near-duplicate deduplication, Apple pagination/star-band cap, Reddit PRAW extraction, Google Play stratification, Manual CSV, PDF chunking, and reporting).

---

## 5. What I Will Not Collect and Why

1. **No logged-in Urban Company pages or app endpoints:** Strictly prohibited by project constraints and Urban Company's terms.
2. **No scrapers for Trustpilot, MouthShut, X, Instagram, or Facebook:** Their terms prohibit automated scraping. Any items from those sites must be sampled manually via `manual_import.csv`.
3. **No YouTube comments:** Disabled per project scope in favor of Google Play + Apple App Store + Reddit.
4. **No PII:** Phone numbers, emails, `@handles`, and Reddit `u/` handles are stripped before storage; reviewer names, usernames, addresses, and profile URLs are never stored.
5. **No translation:** Original language and script (`en`, `hi-latin`, `hi-devanagari`, `mixed`) are preserved for Stage 2 LLM analysis.

---

## 6. Design Choices & Resolved Ambiguities

- **Star-band cap (`<= 50%`):** Applied across the three reporting bands (`1-2`, `3`, `4-5`) relative to the actual kept total so negativity bias cannot exceed 50% even when a feed is heavily skewed toward 1-star reviews.
- **Near-duplicate threshold (`> 0.90`):** Computed via `rapidfuzz.fuzz.ratio` on lowercased, punctuation-stripped text within the same `source_id`, keeping the earliest-dated item and preserving existing corpus rows on reruns.
- **Google Play Store (`S02`):** Added as a first-class automated collector (`google-play-scraper`, stratified 1–5 stars) with `manual_import.csv` fallback, replacing YouTube (`S04`, disabled).
