"""Rebooking Discovery Engine v2 — 6-Tab Interactive Web App (PRD v2 Aligned).

Run locally:
    streamlit run app.py
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from collector.apple import star_band_for_rating
from collector.dedupe import load_corpus
from collector.normalize import normalize_item
from discovery.analytics import (
    NEED_CYCLE_TABLE,
    compute_cuts,
    compute_opportunity_matrix,
    summarize_bias_and_signals,
    wilson_ci,
)
from discovery.ask import CANONICAL_QUESTIONS, answer_question
from discovery.export_json import PROMPT_HISTORY
from discovery.extractor import extract_single_item, load_extractions
from discovery.golden_set import evaluate_golden_set, generate_ai_evidence_log
from discovery.schema import THEME_LABELS
from discovery.skeptic import run_skeptic_pass

# Urban Company palette (electric purple + accessible amber/cyan accents on dark canvas)
CB_PALETTE = ["#6E42E5", "#F59E0B", "#38BDF8", "#FB923C", "#10B981", "#A78BFA"]

SEGMENT_CUE_RE = re.compile(
    r"\b(pg|hostel|bachelor\w*|flatmate\w*|roommate\w*|student\w*|first\s*job|landlord|broker|new\s*city|working\s*professional\w*|living\s*alone|rented\s*flat|shared\s*flat|1bhk|shifting|move[\s-]?in|move[\s-]?out|wfh)\b",
    re.I,
)

st.set_page_config(
    page_title="Urban Company — Rebooking Discovery Engine",
    page_icon="UC",
    layout="wide",
)

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
      html, body, [class*="css"] { font-family: 'Plus Jakarta Sans', system-ui, sans-serif; }
      .uc-header {
        background: #0F0F10;
        border: 1px solid #2C2C30;
        border-radius: 10px;
        padding: 20px 24px;
        margin-bottom: 18px;
      }
      .uc-brand-row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-bottom: 14px; }
      .uc-brand { display: flex; align-items: center; gap: 12px; }
      .uc-badge {
        width: 38px; height: 38px; border-radius: 6px;
        background: #FFFFFF; color: #0F0F10;
        font-weight: 800; font-size: 16px;
        display: inline-flex; align-items: center; justify-content: center;
      }
      .uc-pill {
        background: #1C1C1F; color: #E4E4E7; border: 1px solid #2C2C30;
        border-radius: 9999px; padding: 5px 14px; font-size: 13px;
      }
      .uc-guardrail {
        display: inline-block; background: #141416; color: #D4D4D8;
        border: 1px solid #2C2C30; border-radius: 6px;
        padding: 3px 10px; font-size: 12px; margin-right: 6px; margin-top: 6px;
      }
      .stButton > button[kind="primary"] {
        background-color: #6E42E5 !important;
        border-color: #6E42E5 !important;
        color: #FFFFFF !important;
      }
      .stButton > button[kind="primary"]:hover {
        background-color: #5A31CC !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data
def _load_data():
    corpus = load_corpus("corpus.csv")
    insights = load_extractions("extracted_insights.csv")
    sources_json = {}
    if Path("data/sources.json").exists():
        sources_json = json.loads(Path("data/sources.json").read_text(encoding="utf-8"))
    return corpus, insights, sources_json


def _highlight_segment_cues(text: str) -> str:
    escaped = html.escape(text)
    return SEGMENT_CUE_RE.sub(
        r"<mark style='background-color:#FDE68A;color:#111827;padding:0 3px;border-radius:3px;'>\g<0></mark>",
        escaped,
    )


corpus, insights, sources_json = _load_data()

# ---------------- Persistent Urban Company Header ----------------
st.markdown(
    """
    <div class="uc-header">
      <div class="uc-brand-row">
        <div class="uc-brand">
          <span class="uc-badge">UC</span>
          <div>
            <div style="font-size:18px;font-weight:700;color:#FFFFFF;line-height:1.2;">Urban Company</div>
            <div style="font-size:13px;color:#A1A1AA;">Consumer Growth · Rebooking Discovery Engine</div>
          </div>
        </div>
      </div>
      <div style="font-size:28px;font-weight:700;color:#FFFFFF;margin-bottom:6px;">
        Why do customers book again, or not?
      </div>
      <div style="font-size:14px;color:#D4D4D8;">
        An evidence-backed research engine analyzing public home-services feedback in India to uncover what drives 90-day repeat booking.
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

if not insights:
    st.warning("No v2 extractions found. Run `python -m discovery extract --provider baseline` and `python -m discovery build-data`.")
    st.stop()

summary = summarize_bias_and_signals(insights)
consumer = [i for i in insights if i.service_category != "investor_context"]
skeptic_rows = run_skeptic_pass(insights)
verdict_map = {r["theme_id"]: r["verdict"] for r in skeptic_rows}
opportunities = compute_opportunity_matrix(insights, skeptic_verdicts=verdict_map)
cuts = compute_cuts(insights)

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
    [
        "1. Ask",
        "2. Compare groups",
        "3. Themes & opportunities",
        "4. Sources & bias",
        "5. Evidence log",
        "6. Analyze a post",
    ]
)

# ================= TAB 1: ASK (PRD 4.1) =================
with tab1:
    st.subheader("Ask the Discovery Engine")
    st.caption("Code (not the LLM) computes every count, share, and Wilson 95% interval directly from `extractions.json`. Every quote is verbatim-verified.")

    if "ask_query" not in st.session_state:
        st.session_state["ask_query"] = CANONICAL_QUESTIONS[3][1]

    chip_cols = st.columns(2)
    for idx, (_qid, q_label) in enumerate(CANONICAL_QUESTIONS):
        if chip_cols[idx % 2].button(q_label, key=f"chip_{idx}", use_container_width=True):
            st.session_state["ask_query"] = q_label

    user_q = st.text_input("Or type a free-text discovery question:", value=st.session_state["ask_query"])
    ans = answer_question(user_q, insights)

    with st.container(border=True):
        st.markdown(f"### {ans.headline}")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Items with stated answer (n)", f"{ans.n}")
        ci_str = f"{ans.ci_low_pct}% – {ans.ci_high_pct}%" if ans.ci_low_pct is not None else "Hidden (n < 10)"
        m2.metric("Top Share 95% Wilson CI", ci_str)
        m3.metric("Sources Represented", f"{ans.source_count}")
        m4.metric("Confidence", ans.confidence_label)

        if ans.anecdotal:
            st.warning("Anecdotal sample (n < 30). Treat directionally and validate in user interviews.")

        if ans.bars:
            bar_df = pd.DataFrame(ans.bars)
            x_col = "count" if ans.hide_pct else "share_pct"
            x_label = "Count (n < 10: percentages hidden)" if ans.hide_pct else "Relative Share (%)"
            fig = px.bar(
                bar_df,
                x=x_col,
                y="label",
                orientation="h",
                template="plotly_dark",
                color_discrete_sequence=[CB_PALETTE[0]],
                labels={x_col: x_label, "label": ""},
            )
            fig.update_layout(
                height=280,
                paper_bgcolor="#1C1C1F",
                plot_bgcolor="#1C1C1F",
                margin=dict(l=10, r=10, t=10, b=10),
            )
            st.plotly_chart(fig, use_container_width=True)

        if ans.quotes:
            st.markdown("**Verified Verbatim Quotes:**")
            for q in ans.quotes:
                st.markdown(f"> \"{q['quote']}\"  \n> — `{q['source']}` | Star band: `{q['star_band']}` | ID: `{q['item_id']}`")

        st.info(f"**What this does not tell us:** {ans.caveat}")

# ================= TAB 2: COMPARE GROUPS (PRD 4.2) =================
with tab2:
    st.subheader("Compare Groups (Relative Prevalence Within Collected Data)")
    dim_options = {
        "service_category": "Service Category",
        "city_hint": "City",
        "household_type": "Household Type (includes 'with_family' comparison)",
        "discovery_channel": "How They Found Urban Company (Discovery Channel)",
        "star_band": "Star Rating Band",
        "source_id": "Source",
    }
    selected_dim = st.selectbox("Compare by dimension:", list(dim_options.keys()), format_func=lambda k: dim_options[k])
    dim_rows = cuts.get(selected_dim, [])

    table_rows = []
    for g in dim_rows:
        top = g["themes"][0] if g["themes"] else None
        top_str = "—"
        if top:
            if g["hide_pct"]:
                top_str = f"{top['theme_label']} (n={top['count']})"
            else:
                top_str = f"{top['theme_label']} ({top['share_pct']}%, 95% CI {top['ci_low_pct']}–{top['ci_high_pct']}%)"
        table_rows.append(
            {
                "Group": g["group"],
                "n": g["n"],
                "Flag": "Anecdotal (n<30)" if g["anecdotal"] else "OK",
                "Top Reason / Theme": top_str,
            }
        )
    st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Returned vs. Did Not Return (Stated Outcomes)")
    st.caption("Note: This table shows **association** among items with a stated outcome, **not cause**.")
    outcome_rows = [g for g in cuts.get("outcome", []) if g["group"] != "unknown"]
    if outcome_rows:
        out_table = []
        for g in outcome_rows:
            for t in g["themes"][:3]:
                out_table.append(
                    {
                        "Outcome Group": g["group"],
                        "Group n": g["n"],
                        "Flag": "Anecdotal" if g["anecdotal"] else "OK",
                        "Theme": t["theme_label"],
                        "Theme Count": t["count"],
                        "Share %": "—" if g["hide_pct"] else f"{t['share_pct']}%",
                    }
                )
        st.dataframe(pd.DataFrame(out_table), use_container_width=True, hide_index=True)

# ================= TAB 3: THEMES & OPPORTUNITIES (PRD 4.3) =================
with tab3:
    st.subheader("Opportunity Table — Ranked by P × L × A × R")
    st.caption(
        "`Score = Prevalence (1–5) × Link to Rebooking (1–5) × Addressable from Customer Side (0/3/5) × Reach in Segment (1–5)`. "
        "Themes requiring price cuts, discounts, memberships, or partner-side changes are scored **0** on Addressable (`Out of scope`)."
    )
    opp_df = pd.DataFrame(
        [
            {
                "Theme": r.theme_label,
                "n": r.total_mentions,
                "Share (95% CI)": f"{r.share_pct}% ({r.ci_low_pct}–{r.ci_high_pct}%)",
                "P": r.prevalence_score,
                "L": r.link_score,
                "A": r.addressable_score,
                "R": r.reach_score,
                "Score": r.score,
                "Skeptic Verdict": r.skeptic_verdict,
                "1–2★": r.low_star_count,
                "4–5★": r.high_star_count,
            }
            for r in opportunities
        ]
    )
    st.dataframe(opp_df, use_container_width=True, hide_index=True)

    chart_df = pd.DataFrame([r.to_dict() for r in opportunities]).melt(
        id_vars=["theme_label"],
        value_vars=["low_star_count", "mid_star_count", "high_star_count", "unrated_count"],
        var_name="Band",
        value_name="Items",
    )
    chart_df["Band"] = chart_df["Band"].map(
        {
            "low_star_count": "1–2 Star",
            "mid_star_count": "3 Star",
            "high_star_count": "4–5 Star (Satisfied)",
            "unrated_count": "Unrated",
        }
    )
    fig_opp = px.bar(
        chart_df,
        x="Items",
        y="theme_label",
        color="Band",
        orientation="h",
        template="plotly_dark",
        title="Theme Prevalence by Rating Band (Relative Within Collected Corpus)",
        color_discrete_sequence=CB_PALETTE,
    )
    fig_opp.update_layout(
        height=420,
        yaxis_title="",
        paper_bgcolor="#1C1C1F",
        plot_bgcolor="#1C1C1F",
        margin=dict(l=10, r=10, t=40, b=10),
    )
    st.plotly_chart(fig_opp, use_container_width=True)

# ================= TAB 4: SOURCES & BIAS (PRD 4.4) =================
with tab4:
    st.subheader("Sources & Compliance Tiers")
    if sources_json.get("sources"):
        st.dataframe(pd.DataFrame(sources_json["sources"]), use_container_width=True, hide_index=True)

    b1, b2 = st.columns(2)
    with b1:
        st.markdown("### Bias 1: Negative Skew Calibration")
        bands = summary["star_bands"]
        rated = bands.get("1-2", 0) + bands.get("3", 0) + bands.get("4-5", 0)
        lo_p = round(bands.get("1-2", 0) / max(1, rated) * 100.0, 1)
        hi_p = round(bands.get("4-5", 0) / max(1, rated) * 100.0, 1)
        st.write(
            f"- **Collected rating mix (50% band cap enforced):** `1–2★` = **{lo_p}%**, `4–5★` = **{hi_p}%** (vs. public UC App Store/Play Store average ~4.6–4.8★).\n"
            f"- **Why rating-band cuts matter:** `Post-Service Memory Gap` and `Single-Category Mental Model` appear predominantly in **4–5★ satisfied reviews**, whereas `Schedule & Slot Friction` concentrates in **1–2★**."
        )
    with b2:
        st.markdown("### Bias 2: Silent Non-Returners")
        st.write(
            f"- **Items with no Urban Company mention (`uc_mentioned=false`):** **{summary['uc_mentioned_false']}**\n"
            f"- **Explicit 'went local' outcomes:** **{summary['went_local_count']}**\n"
            "- **Closing the remaining gap:** Public posts never capture silent satisfied customers who simply stopped opening the app. Primary user interviews (Part 3: 5–6 young working professionals, split between returners and non-returners) directly close this gap."
        )

    st.markdown("### Category Need-Cycle vs. 90-Day Repeat Window")
    st.dataframe(pd.DataFrame(NEED_CYCLE_TABLE), use_container_width=True, hide_index=True)

# ================= TAB 5: EVIDENCE LOG (PRD 4.5) =================
with tab5:
    st.subheader("Quality Tiles & Validation (AI Evidence Log)")
    eval_res = evaluate_golden_set("golden_set.csv")
    q1, q2, q3, q4 = st.columns(4)
    q1.metric("Verbatim Quote-Match Rate", f"{summary['quote_match_rate_pct']}%")
    q2.metric("Failed Quote Verifications", f"{sum(1 for i in insights if not i.quote_verified)}")
    q3.metric("Two-Model Disagreement", "Pending 20% second-model run")
    q4.metric("Golden Set Size", f"{eval_res['labelled_rows']} / {eval_res['total_rows']} labelled")

    st.markdown("### Golden Set Per-Field Agreement (6 Fields)")
    if eval_res["field_agreement"]:
        gs_rows = [
            {
                "Field": field,
                "Labelled": st_d["total"],
                "Matches": st_d["match"],
                "Agreement %": f"{st_d['accuracy_pct']}%" if st_d["accuracy_pct"] is not None else "Pending",
                "Failure Patterns": ", ".join(st_d["top_failure_patterns"]) or "—",
            }
            for field, st_d in eval_res["field_agreement"].items()
        ]
        st.dataframe(pd.DataFrame(gs_rows), use_container_width=True, hide_index=True)

    st.markdown("### Skeptic Pass Verdicts")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Theme": s["theme_label"],
                    "Verdict": s["verdict"],
                    "Score": s["score"],
                    "n": s["n"],
                    "Counter-Evidence": "; ".join(s["counter_evidence"]),
                }
                for s in skeptic_rows
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("### Prompt Version History")
    st.dataframe(pd.DataFrame(PROMPT_HISTORY), use_container_width=True, hide_index=True)

    log_md = Path("AI_Evidence_Log.md").read_text(encoding="utf-8") if Path("AI_Evidence_Log.md").exists() else generate_ai_evidence_log()
    st.download_button(
        "Export Evidence Log (Markdown for Google Doc)",
        data=log_md,
        file_name="AI_Evidence_Log.md",
        mime="text/markdown",
        type="primary",
    )

# ================= TAB 6: ANALYZE A POST (PRD 4.6) =================
with tab6:
    st.subheader("Analyze a Post (Live Verification Sandbox)")
    st.caption("Enter 20–2,000 characters. Pasted text is **never stored**. Verbatim quote check runs in code before displaying any quote.")

    if "analyze_text" not in st.session_state:
        st.session_state["analyze_text"] = (
            "Moved to Bangalore for my first job and booked Urban Company for AC service in my shared flat. "
            "The technician did a clean job, but when our bathroom tap leaked two months later my flatmate just called the landlord's local plumber."
        )

    pasted = st.text_area("Paste a review, Reddit post, or customer quote:", key="analyze_text", max_chars=2000, height=130)
    ac1, ac2, ac3 = st.columns([1, 1, 2])
    analyze_clicked = ac1.button("Analyze", type="primary", use_container_width=True)
    if ac2.button("Clear", use_container_width=True):
        st.session_state["analyze_text"] = ""
        st.rerun()
    provider_choice = ac3.selectbox("Model", ["auto", "gemini", "baseline", "groq"], index=0, label_visibility="collapsed")

    if analyze_clicked:
        cleaned = (pasted or "").strip()
        if len(cleaned) < 20:
            st.info("Please paste at least 20 characters (up to 2,000) to run an analysis.")
        else:
            item = normalize_item(
                source_id="LIVE",
                source_name="Live Post Analysis",
                text=cleaned,
                item_type="live_post",
                collection_method="interactive",
                min_text_length=20,
            )
            assert item is not None
            try:
                res = extract_single_item(item, provider=provider_choice)
            except Exception:
                res = extract_single_item(item, provider="baseline")

            st.markdown("**Input with Segment Cue Words Highlighted (PII stripped):**")
            st.markdown(_highlight_segment_cues(item.text), unsafe_allow_html=True)

            r1, r2, r3, r4 = st.columns(4)
            r1.metric("Segment Fit", res.segment_fit)
            r2.metric("Category", res.service_category)
            r3.metric("Who Turned To", res.who_turned_to)
            r4.metric("Outcome", res.outcome)

            st.success(f"**Matched Theme:** {THEME_LABELS.get(res.opportunity_theme, res.opportunity_theme)}  |  **Trigger:** `{res.trigger}`  |  **Household:** `{res.household_type}`")

            if res.quote_verified and res.evidence_quote:
                st.markdown(f"**Quote Check (`Verified verbatim`):** \"{res.evidence_quote}\"")
            else:
                st.warning("**Quote Check:** Quote could not be verified (hidden).")

            st.info(
                "**What this does not tell us:** A single post shows one person's account, not population prevalence or causal proof of 90-day retention."
            )
            st.caption(f"Model: `{res.extractor_provider}` | Prompt: `{res.prompt_version}` | Confidence: `{res.confidence:.2f}`")
