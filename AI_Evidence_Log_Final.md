# AI Evidence Log — Urban Company 90-Day Repeat Discovery Engine

**Business Goal:** Increase the share of customers who complete another booking (in any category) within 90 days of a completed core-category anchor booking *(excluding InstaHelp, redos, warranty claims, and refunded bookings; repeat customers drive ~84% of Urban Company's Net Transaction Value)*.  
**Target Segment:** Students and early-career working professionals (ages ~23–27; bachelors living in PGs, hostels, shared flats, or rented flats in Indian metro cities).  
**Hard Solution Constraint:** Customer-side only — no discounts, coupons, memberships, price changes, or changes to service professional pay or management.

---

## 1. Executive Summary: What the Engine Built & What We Learned About Its Limits

Before forming problem hypotheses or interviewing users, we built a compliant, two-stage AI Discovery Engine (**Stage 1 Collector** → **Stage 2 Structured Extractor, Bias-Adjusted Quantifier, Skeptic Pass & Deterministic Ask Interface**) that analyzed **1,269 unique public items** across App Store reviews, Google Play reviews, and official Urban Company investor disclosures.

**Key takeaway from validating the engine:** Automated extraction is strong at routing high-level signals (`who_turned_to`: **90%**, `segment_fit`: **90%**, `verbatim quote verification`: **100%**), but **fails systematically on polarity and scope** when relying on keyword/baseline rules (`theme`: **50%**, `outcome`: **50%**) and even misses sentiment nuance on LLMs (Gemini misread a negative 3★ bathroom-cleaning review as satisfied). Documenting these exact failure modes directly shaped our prompt v2.0 guardrails, forced us to downgrade/cut weak themes in our Skeptic Pass, and proved why **primary user interviews (Part 3)** are non-negotiable for uncovering why satisfied young working professionals silently fail to rebook.

---

## 2. Sources, Volume & Compliance Audit

All data was collected strictly from permitted public sources. **Zero** logged-in Urban Company pages, app endpoints, or private groups were accessed. Phone numbers, emails, `@handles`, usernames, and profile URLs were stripped before storage (`collector/normalize.py`), and exact + near-duplicate deduplication (`rapidfuzz > 0.90` within source) ensured idempotency.

| Source ID | Source | Collection Method | Access Tier | Unique Items Kept | Window | Compliance Decision & Rationale |
| --- | --- | --- | --- | --- | --- | --- |
| **S01** | Apple App Store (India, App ID `1032480595`) | Public Apple customer-reviews RSS JSON feed (pages 1–10, ≥1.5s delay, 50% star-band cap) | **Tier A** (Official public feed) | **480** | Oct–Dec 2026 | **Permitted** — unauthenticated public feed; author names discarded. |
| **S02** | Google Play Store (India, `com.urbanclap.urbanclap`) | Stratified 1–5★ collection via `google-play-scraper` (≥1.5s delay, 50% star-band cap; `manual_import.csv` fallback built) | **Tier B** (Unofficial library, opt-in) | **450** | Oct–Dec 2026 | **Use (ToS risk logged)** — public non-logged-in reviews only; `userName`/`userImage` ignored; manual fallback retained. |
| **S07** | Urban Company Investor Relations (`investorrelations.urbancompany.com/financials`) | 9 official PDFs (Q3 FY26–Q2 FY27 Shareholder Letters + Q2 FY26–Q2 FY27 Earnings Call Transcripts) extracted & chunked (~500 words/chunk via PyMuPDF; 16 boilerplate chunks deduped) | **Tier A** (Official public PDFs) | **339** | Q2 FY26–Q2 FY27 | **Public** — grounds repeat-customer NTV (~84%), cohort behavior, and InstaHelp vs. core-category mix. |
| **S03 / S09** | Reddit (`r/bangalore`, `r/mumbai`, `r/pune`, `r/hyderabad`, `r/gurgaon`, `r/IndiaHomeMaintenance`) | Official PRAW module built; Reddit self-service app creation returned `Max clients have been reached` / requires API registration approval | **Tier A / Tier C fallback** | **0** *(manual capture path ready)* | Last 12 months | **Fallback logged** — per PRD risk mitigation, no unauthorized scraping attempted; manual capture via `manual_import.csv` used where needed. |
| **S04** | YouTube Comments | Disabled in config | Excluded | **0** | — | **Excluded** — deprioritized in favor of App Store + Play Store + official investor disclosures. |
| **S05 / S06 / S08** | Trustpilot, MouthShut, UC locality pages, social media | No automated scrapers built | **Tier C** (Manual only) | **0** | — | **Manual only** — site ToS prohibit automated scraping. |
| **Total** | **3 active automated sources** | **Idempotent, PII-stripped corpus** | — | **1,269** | — | **Zero logged-in UC pages or app scraping.** |

---

## 3. How Public-Data Biases Were Accounted For

Public reviews suffer from two structural distortions that would mislead a naive PM:

1. **Negativity Skew (Over-representation of bad experiences):**
   - Urban Company's public store rating averages ~4.6–4.8★, yet raw unstratified review feeds over-index on 1★ complaints.
   - **Control:** Both Apple (`S01`) and Google Play (`S02`) collectors enforce a **≤50% cap on every star band** (`1–2★`, `3★`, `4–5★`). Our resulting 930 consumer reviews are balanced: **`1–2★` = 383 (41.2%)**, **`3★` = 153 (16.5%)**, **`4–5★` = 394 (42.4%)**.
   - Every opportunity theme is sliced by rating band so we explicitly separate *operational failure churn* (concentrated in 1–2★) from *why satisfied 4–5★ users still fail to rebook*.

2. **Silent Non-Returners & Segment Visibility Gap:**
   - Customers who had an acceptable booking and simply never opened the app again leave almost no trace in app reviews.
   - Furthermore, app-store reviewers rarely state their living arrangement (`PG`, `flatmate`, `first job`, `bachelor`): only **5 / 1,269 (0.4%)** matched explicit segment keywords in raw text.
   - **Control:** We paired consumer reviews with (a) explicit tracking of `went_local` outcomes (`n = 32`), (b) a **Category Need-Cycle vs. 90-Day Window** audit (showing AC, Pest Control, and Painting naturally exceed 90 days and therefore *require* cross-category repeat), (c) official investor cohort disclosures (`S07`), and (d) our **Skeptic Pass**, which downgraded/flagged every theme lacking explicit young-pro segment evidence so **Part 3 primary interviews** carry the decisive validation weight.

---

## 4. 20-Item Golden Set Validation (Engine vs. Hand Labels)

I sampled a stratified **20-item Golden Set** (`golden_set.csv`) spanning `S01` Apple App Store and `S02` Google Play Store across `1–2★`, `3★`, and `4–5★` bands, and hand-labelled all 6 structured fields (`category`, `who_turned_to`, `outcome`, `theme`, `trigger`, `segment_fit`) independently as a PM before evaluating engine agreement.

### 4.1 Per-Field Agreement Summary

| Field | Hand-Labelled (n) | Exact Matches | Agreement % | Primary Failure Patterns Observed |
| --- | --- | --- | --- | --- |
| **who_turned_to** | 20 | 18 | **90.0%** | `competitor_app → urban_company` (1x: InstaHelp misread as competitor); `maid_or_cook → urban_company` (1x: "insta maid" misread as local maid) |
| **segment_fit** | 20 | 18 | **90.0%** | `not_target → unknown` (1x); `unknown → not_target` (1x: missed "spouse" cue) |
| **category** | 20 | 14 | **70.0%** | `other → ac_appliance` (3x: laptop & RO filter repairs missed); `plumbing_electrical → other` (1x: `"utensils under the tap"` false positive); `multi_category → ac_appliance` (1x) |
| **trigger** | 20 | 13 | **65.0%** | `unknown → routine_planned` (5x: multi-day/regular usage cues missed); `unknown → breakdown_urgent` (2x: broken laptop / non-rotating washing machine drum) |
| **outcome** | 20 | 10 | **50.0%** | `did_not_return → returned` (4x: loyal multi-year users with 5★ reviews mislabelled as one-and-done); `did_not_return → unknown` (2x: single positive review with no repeat info) |
| **theme** | 20 | 10 | **50.0%** | **Polarity inversion** (`"right on time"` / `"professional"` in 5★ praise coded as `coordination_and_slot_friction` or `quality_and_rebooking_anxiety`, 4x); support failures coded as slot friction (2x); discount request coded as `post_service_memory_gap` (1x) |

### 4.2 Complete 20-Item Golden Set Audit Table

| # | Item ID | Src | ★ | Excerpt (Verbatim) | Engine Theme / Outcome | PM Hand Label (Theme / Outcome) | Match? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `426efd4a771d1e5f` | S01 | 2 | *"I have taken two different services... insta help... does not provide a better salary"* | `slot_friction` / `churned` | `price_discount_out_of_scope` / `returned` | Corrected |
| 2 | `e9736eef9db11803` | S01 | 5 | *"Instahelp is overrated... Writing this review after more than 20 bookings... utensils under the tap"* | `slot_friction` / `did_not_return` (`plumbing`) | `quality_anxiety` / `returned` (`other` — InstaHelp) | Corrected |
| 3 | `0f4c80e561b0486f` | S01 | 3 | *"Help section sends you to an AI chatbot... no easy way to reach an actual person"* | `support_friction` / `unknown` | `support_friction` / `unknown` | Exact (6/6) |
| 4 | `ee8426257e12f10c` | S01 | 1 | *"purchased a 3-day package... professional scheduled for the third day never showed up"* | `slot_friction` / `churned` | `slot_friction` / `churned` | 5/6 |
| 5 | `0e4c46ec1e7fd142` | S01 | 5 | *"worried if we could avail additional cleaning services... staff were very cooperative and professional"* | `quality_anxiety` / `did_not_return` | `upfront_scope_clarity` / `unknown` | Corrected |
| 6 | `f05d489966f6a94a` | S02 | 3 | *"app cancels alot of bookings... i would not book continuous service"* | `slot_friction` / `unknown` | `slot_friction` / `did_not_return` | 4/6 |
| 7 | `99ef56340b6770a9` | S01 | 1 | *"relying heavily on Ria, its chatbot... lack of transparency and potential overcharging"* | `slot_friction` / `churned` | `support_friction` / `churned` | 5/6 |
| 8 | `d1fdb190b44d5519` | S01 | 5 | *"using Urban Company for quite some time now for a variety of services... salon, cleaning, carpentry, plumbing"* | `quality_anxiety` / `did_not_return` | `other` (praise) / `returned` | Partial |
| 9 | `405ca330a9ab50fb` | S02 | 3 | *"Please introduce loyalty discounts, special offers for repeat bookings"* | `memory_gap` / `unknown` | `price_discount_out_of_scope` / `returned` | Corrected |
| 10 | `253dd4e8b7b5042e` | S01 | 1 | *"washing machine repair... claimed a rat bite... quoted ₹2,500... contacted a [local technician]"* | `upfront_scope_clarity` / `went_local` | `upfront_scope_clarity` / `went_local` | 4/6 |
| 11 | `44f1f6aef3077a9d` | S01 | 5 | *"Incredible Experience with Body Spa... right on time... focused and professional"* | `slot_friction` / `did_not_return` | `other` (praise) / `unknown` | Partial |
| 12 | `086a9ccd0fbccd07` | S02 | 3 | *"Plus Membership is a scam... cost 10% to 20% more... verified with my spouse's account"* | `price_discount_out_of_scope` / `churned` | `price_discount_out_of_scope` / `churned` | 5/6 |
| 13 | `f559dacff890eb11` | S01 | 1 | *"Incomplete Laptop Repair, Extra Charge Demand... quotation of Rs. 6,000"* | `upfront_scope_clarity` / `churned` | `upfront_scope_clarity` / `churned` | 4/6 |
| 14 | `4efc00254461d201` | S01 | 5 | *"excellent experience... They always arrive on time... call in advance to coordinate"* | `slot_friction` / `did_not_return` | `other` (praise) / `returned` | Partial |
| 15 | `4ef27d1e5f897ed1` | S02 | 3 | *"repaired my laptop... trying to reach out ever since and no response... warranty has expired"* | `support_friction` / `churned` | `support_friction` / `churned` | 5/6 |
| 16 | `6be921ab11762f26` | S01 | 1 | *"one full month since I placed the filter order... failed to provide a proper tracking ID"* | `slot_friction` / `churned` | `support_friction` / `churned` | 4/6 |
| 17 | `e56123074c12fee0` | S01 | 5 | *"book their preferred professional for an entire month... booking every single day isn't practical"* | `quality_anxiety` / `returned` | `quality_anxiety` / `returned` | Exact (6/6) |
| 18 | `9ea60ed8b8890ee0` | S02 | 3 | *"using UC from 2020... not happy about their insta maid services... begs for a five star rating"* | `quality_anxiety` / `went_local` | `quality_anxiety` / `returned` | 3/6 |
| 19 | `045a18b2e83ccabf` | S01 | 1 | *"booked a root touch-up... suggested global hair colour instead... not a single strand coloured"* | `slot_friction` / `churned` | `upfront_scope_clarity` / `churned` | 5/6 |
| 20 | `623d2665c8df383d` | S01 | 4 | *"Insta help... earlier staff were quite good... newer ones are not good... other deep cleaning services"* | `quality_anxiety` / `did_not_return` | `quality_anxiety` / `returned` | 4/6 |

---

## 5. Places Where I Rejected or Corrected AI Output (4 Documented Cases)

### Case 1 — Rejecting a False-Positive Scope/Metric Leak (`405ca330a9ab50fb`, S02, 3★)
- **Quote:** *"Please introduce loyalty discounts, special offers for repeat bookings, and exclusive benefits for long-term customers."*
- **What the engine predicted:** `opportunity_theme = post_service_memory_gap`, `outcome = unknown`.
- **Why I rejected it:** The engine latched onto the phrase *"repeat bookings"* and inflated our #1 customer-side theme (`post_service_memory_gap`). In reality, the customer is explicitly asking for **loyalty discounts** — which is strictly **out of scope** under our business constraints.
- **Action taken:** Reclassified to `price_discount_out_of_scope` (`addressable_score = 0`, Skeptic Verdict = `Out of scope`) and moved the out-of-scope price/discount rule to highest precedence in `v2.0` so discount requests can never contaminate addressable themes.

### Case 2 — Rejecting Positive-Review Polarity Inversion (`0e4c46ec1e7fd142`, S01, 5★)
- **Quote:** *"I was worried if we could avail additional cleaning services apart from the ones we opted in the app... urban company staff were very cooperative and professional."*
- **What the engine predicted:** `opportunity_theme = quality_and_rebooking_anxiety`, `outcome = did_not_return`.
- **Why I rejected it:** The engine triggered on the word *"professional"* and coded a 5-star praise review as *"rebooking anxiety"* (same polarity bug hit 3 other 5★ reviews where *"right on time"* triggered `coordination_and_slot_friction`). The real, subtle customer-side insight in this review is **pre-booking scope anxiety** (*"worried if we could avail additional cleaning services"*).
- **Action taken:** Corrected theme to `upfront_scope_and_addon_clarity` and outcome to `unknown`. Documented in the Skeptic Pass that high 4–5★ counts on keyword-extracted themes must be treated with caution and verified via LLM extraction + user interviews.

### Case 3 — Rejecting InstaHelp Contamination & Keyword Collision (`e9736eef9db11803`, S01, 5★ & `426efd4a771d1e5f`, S01, 2★)
- **Quote (`e9736eef9db11803`):** *"Instahelp is overrated... Writing this review after more than 20 bookings and many of them just keep the utensils under the tap..."*
- **What the engine predicted:** `service_category = plumbing_electrical`, `outcome = did_not_return` (and on `426efd4a771d1e5f`, `who_turned_to = competitor_app` for partner-salary complaints on InstaHelp).
- **Why I rejected it:** Two compounding errors: (1) *"utensils under the tap"* false-matched `plumbing_electrical`, and (2) **InstaHelp (quick-service housekeeping) is explicitly excluded from our 90-day anchor metric**, while partner salary/supplies are out of scope. Treating InstaHelp reviews as core-category plumbing would distort our product roadmap.
- **Action taken:** Reclassified both out of core plumbing / competitor-app, flagged InstaHelp noise explicitly in our discovery findings, and added explicit InstaHelp exclusion guidance to our LLM prompt and interview screener.

### Case 4 — Correcting Live Gemini LLM Sentiment Misclassification (`9e0052cb01bfe511`, S02, 3★, Gemini `gemini-flash-lite-latest`)
- **Quote:** *"bathroom cleaning was very bad service only he cleaned the floors but he in not cleaned the walls"*
- **What Gemini predicted:** `rebooking_signal = one_and_done_satisfied` (`confidence = 0.90`).
- **Why I rejected it:** Even a frontier LLM was misled by the neutral `3★` rating metadata and ignored the explicit negative text (*"very bad service... not cleaned the walls"*), misclassifying an incomplete-execution complaint as a *satisfied* user.
- **Action taken:** Corrected to `churned_bad_experience` / `quality_and_rebooking_anxiety`, and reinforced the PRD v2 rule that **LLM outputs are never trusted unverified**: every quote is checked verbatim in code, every count is computed in code (never by the model), and all top opportunities undergo a Skeptic Pass before informing interviews.

---

## 6. Skeptic Pass & What Moves Forward to Primary User Research

Applying our PRD v2 rubric (`Score = Prevalence × Link × Addressable × Reach`, where price/discount/partner-pay = `0` Addressable) and running the Skeptic Pass yielded clear, honest prioritization:

| Opportunity Theme | n | Relative Share (95% Wilson CI) | Score (P×L×A×R) | Skeptic Verdict | PM Decision for Part 3 Interviews |
| --- | --- | --- | --- | --- | --- |
| **Post-Service Memory Gap** | 236 | 25.4% (22.7%–28.3%) | **625** | **Keep with caveat** | Top hypothesis to probe with satisfied non-returners (23–27): what happens in the 2–8 weeks after a smooth booking? |
| **Schedule & Slot Coordination Friction** | 186 | 20.0% (17.6%–22.7%) | **180** | **Keep with caveat** | Probe weekday office/WFH constraints and weekend slot friction among young working professionals. |
| **Post-Booking Support & Follow-Up Friction** | 100 | 10.8% (8.9%–12.9%) | **60** | **Downgraded** | 81% skewed to 1–2★ operational failures; low customer-side product leverage. |
| **Upfront Scope & Add-On Clarity** | 15 | 1.6% (1.0%–2.6%) | **25** | **Cut (anecdotal)** | Small public `n`, but strong qualitative signal in Golden Set (`0e4c46ec1e7fd142`, `253dd4e8b7b5042e`) — keep as a secondary interview probe. |
| **Price / Discount / Fee Complaints** | 21 | 2.3% (1.5%–3.4%) | **0** | **Out of scope** | Explicitly excluded per customer-side-only constraint. |

**Bottom line:** Our AI Discovery Engine succeeded in sizing macro patterns across **1,269 items**, isolating non-discount customer-side hypotheses, and exposing where public app-store data goes blind (InstaHelp noise, polarity errors, and the near-total absence of explicit young-working-professional living-context cues). Those exact blind spots now define our **Part 3 interview protocol** with 5–6 young working professionals (both 90-day returners and non-returners).
