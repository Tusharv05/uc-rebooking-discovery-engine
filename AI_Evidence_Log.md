# AI Evidence Log — Rebooking Discovery Engine v2

Generated: `2026-12-05T11:22:52+00:00`  
Target Segment: **Students & Early Professionals (23–27, bachelors, PG / hostel / shared flat / rented flat)**  
Constraint: **Customer-side only (no discounts, coupons, memberships, price changes, or partner-pay changes)**

## 1. Sources & Volume Analyzed

- **Total unique items analyzed:** 1269
- **Consumer feedback items:** 928 | **Investor PDF chunks (`S07`):** 341
- **Verbatim quote-match rate:** 100.0%

| Source | Unique Items |
| --- | --- |
| S01 (Apple App Store (India)) | 480 |
| S02 (Google Play Store (India)) | 450 |
| S07 (Public Investor Docs & Transcripts) | 339 |

## 2. Bias Controls (Negativity Skew & Silent Non-Returners)

- **Negativity skew:** Stratified collection caps every star band at <=50%. Consumer mix: `1-2 star` = 381, `3 star` = 153, `4-5 star` = 394, `unrated` = 0.
- **Silent non-returners:** `uc_mentioned=false` = 750; explicit `went_local` = 32; paired with category need-cycle table vs. 90-day window and primary user interviews.
- **Segment uncertainty:** Explicit vs. inferred vs. unknown segment_fit tracked separately; `with_family` included as comparison group.

## 3. Quantified Opportunities (Score = P × L × A × R, Wilson 95% CI, Skeptic Verdict)

| Theme | n | Share (95% CI) | P | L | A | R | Score | Skeptic Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Schedule & Slot Coordination Friction | 189 | 20.4% (17.9–23.1%) | 4 | 3 | 3 | 5 | **180** | Keep with caveat |
| Professional Consistency & Rebook Anxiety | 99 | 10.7% (8.8–12.8%) | 2 | 5 | 3 | 4 | **120** | Keep with caveat |
| Post-Service Memory Gap | 209 | 22.5% (20.0–25.3%) | 4 | 5 | 5 | 1 | **100** | Keep with caveat |
| Post-Booking Support & Follow-Up Friction | 102 | 11.0% (9.1–13.2%) | 2 | 5 | 3 | 2 | **60** | Downgraded |
| Unsure if Urban Company covers other home problems | 54 | 5.8% (4.5–7.5%) | 1 | 5 | 5 | 1 | **25** | Cut |
| Upfront Scope & Add-On Clarity | 17 | 1.8% (1.1–2.9%) | 1 | 5 | 5 | 1 | **25** | Cut |
| Local & Househelp Habit Default | 15 | 1.6% (1.0–2.6%) | 1 | 5 | 3 | 1 | **15** | Cut |
| Episodic Move-In / Seasonal-Only Usage | 1 | 0.1% (0.0–0.6%) | 1 | 3 | 5 | 1 | **15** | Cut |
| Other / General Feedback | 188 | 20.3% (17.8–23.0%) | 4 | 1 | 1 | 1 | **4** | Cut |
| Price / Discount / Fee Complaints (Out of Scope) | 54 | 5.8% (4.5–7.5%) | 1 | 5 | 0 | 5 | **0** | Out of scope |

## 4. Golden Set Validation (20 Hand-Labelled Items)

- **Progress:** 20 / 20 hand-labelled in `golden_set.csv`

| Field | Agreement % | Top Failure Patterns |
| --- | --- | --- |
| category | 70.0% | other -> ac_appliance (3x), plumbing_electrical -> other (1x), multi_category -> ac_appliance (1x) |
| who_turned_to | 90.0% | competitor_app -> urban_company (1x), maid_or_cook -> urban_company (1x) |
| outcome | 50.0% | did_not_return -> returned (4x), did_not_return -> unknown (2x), churned_bad_experience -> returned (1x) |
| theme | 50.0% | coordination_and_slot_friction -> post_service_support_and_warranty_friction (2x), coordination_and_slot_friction -> other (2x), coordination_and_slot_friction -> price_discount_out_of_scope (1x) |
| trigger | 65.0% | unknown -> routine_planned (5x), unknown -> breakdown_urgent (2x) |
| segment_fit | 90.0% | not_target -> unknown (1x), unknown -> not_target (1x) |

## 5. Places Where I Rejected or Corrected AI Output (3 Logged Cases)

- **`426efd4a771d1e5f` (S01)**: Engine misread UC InstaHelp as competitor_app and coded partner-pay/supplies as slot friction. Partner pay/management is explicitly Out of Scope; also user took 2 services (returned). *(Excerpt: "Servers are good at service but the urban company itself is not good and neither is the app.. I have taken two different services from urban...")*
- **`e9736eef9db11803` (S01)**: False-positive category: engine saw 'tap' in 'utensils under the tap' and tagged plumbing_electrical. Actually InstaHelp (excluded from core metric) + 20+ repeat bookings. *(Excerpt: "Instahelp is overrated and flawed at many levels , Other services are good and convenient.. Newly categorisation, gold and standard has Made...")*
- **`0e4c46ec1e7fd142` (S01)**: Rejected polarity error: 5-star praise ('professional') was coded as quality_and_rebooking_anxiety. Real insight is pre-booking uncertainty on add-on scope ('worried if we could avail additional cleaning services'). *(Excerpt: "Professional and very co-operative. Had booked for deep cleaning a week ago. Booking was user-friendly and hassle-free. I was worried if we ...")*
- **`405ca330a9ab50fb` (S02)**: Rejected theme: engine matched 'repeat bookings' to post_service_memory_gap, but the customer is explicitly asking for loyalty discounts/offers — must be scored 0 (price_discount_out_of_scope). *(Excerpt: "I am giving 3 stars because Urban Company provides attractive offers and discounts mainly to new users and first-time bookings, while loyal ...")*

## 6. Skeptic Pass (Challenged & Killed Insights)

- **Schedule & Slot Coordination Friction** — Verdict: **Keep with caveat** (n=189, score=180). Counter-evidence: Only 0 items explicitly state young-pro living context (26 inferred); primary interviews must confirm segment fit.
- **Professional Consistency & Rebook Anxiety** — Verdict: **Keep with caveat** (n=99, score=120). Counter-evidence: Only 1 items explicitly state young-pro living context (19 inferred); primary interviews must confirm segment fit.
- **Post-Service Memory Gap** — Verdict: **Keep with caveat** (n=209, score=100). Counter-evidence: Only 0 items explicitly state young-pro living context (2 inferred); primary interviews must confirm segment fit.
- **Post-Booking Support & Follow-Up Friction** — Verdict: **Downgraded** (n=102, score=60). Counter-evidence: Only 0 items explicitly state young-pro living context (14 inferred); primary interviews must confirm segment fit.; Heavily skewed toward 1-2 star complaints (78.4%); may reflect operational failure rather than silent non-return.
- **Unsure if Urban Company covers other home problems** — Verdict: **Cut** (n=54, score=25). Counter-evidence: Only 0 items explicitly state young-pro living context (2 inferred); primary interviews must confirm segment fit.
- **Upfront Scope & Add-On Clarity** — Verdict: **Cut** (n=17, score=25). Counter-evidence: Small sample (n=17 < 30); treat as anecdotal until interviews confirm.; Only 0 items explicitly state young-pro living context (5 inferred); primary interviews must confirm segment fit.
- **Local & Househelp Habit Default** — Verdict: **Cut** (n=15, score=15). Counter-evidence: Small sample (n=15 < 30); treat as anecdotal until interviews confirm.; Only 0 items explicitly state young-pro living context (1 inferred); primary interviews must confirm segment fit.
- **Episodic Move-In / Seasonal-Only Usage** — Verdict: **Cut** (n=1, score=15). Counter-evidence: Small sample (n=1 < 30); treat as anecdotal until interviews confirm.; Appears in only 1 source type; risk of single-platform bias.; Only 0 items explicitly state young-pro living context (0 inferred); primary interviews must confirm segment fit.; Heavily skewed toward 1-2 star complaints (100.0%); may reflect operational failure rather than silent non-return.
- **Other / General Feedback** — Verdict: **Cut** (n=188, score=4). Counter-evidence: Only 0 items explicitly state young-pro living context (5 inferred); primary interviews must confirm segment fit.; Catch-all bucket without a specific customer-side mechanism.
- **Price / Discount / Fee Complaints (Out of Scope)** — Verdict: **Out of scope** (n=54, score=0). Counter-evidence: Requires price cuts, coupons, memberships, or professional-pay changes, which are prohibited by project constraints.
