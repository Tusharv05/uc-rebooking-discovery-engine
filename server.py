"""FastAPI server for the Stitch-styled Rebooking Discovery Engine v2.

Run locally:
    uvicorn server:app --reload --port 8000
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from collector.dedupe import load_corpus
from collector.normalize import normalize_item
from discovery.analytics import (
    NEED_CYCLE_TABLE,
    compute_cuts,
    compute_opportunity_matrix,
    filter_core_consumer,
    summarize_bias_and_signals,
)
from discovery.ask import CANONICAL_QUESTIONS, answer_question
from discovery.export_json import PROMPT_HISTORY, export_static_data_bundle
from discovery.extractor import extract_single_item, load_extractions
from discovery.golden_set import evaluate_golden_set, generate_ai_evidence_log
from discovery.schema import THEME_LABELS
from discovery.skeptic import run_skeptic_pass

ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = ROOT / "frontend"
DATA_DIR = ROOT / "data"

SEGMENT_CUE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("PG", re.compile(r"\bpg\b", re.I)),
    ("hostel", re.compile(r"\bhostel\b", re.I)),
    ("bachelor", re.compile(r"\bbachelor\w*\b", re.I)),
    ("flatmate", re.compile(r"\bflatmate\w*\b", re.I)),
    ("roommate", re.compile(r"\broommate\w*\b", re.I)),
    ("student", re.compile(r"\bstudent\w*\b", re.I)),
    ("first job", re.compile(r"\bfirst\s+job\b", re.I)),
    ("landlord", re.compile(r"\blandlord\b", re.I)),
    ("broker", re.compile(r"\bbroker\b", re.I)),
    ("new city", re.compile(r"\bnew\s+city\b", re.I)),
    ("working professional", re.compile(r"\bworking\s+professional\w*\b", re.I)),
    ("living alone", re.compile(r"\bliving\s+alone\b", re.I)),
    ("rented flat", re.compile(r"\brented\s+flat\b", re.I)),
    ("shared flat", re.compile(r"\bshared\s+flat\b", re.I)),
    ("shifting", re.compile(r"\bshift(?:ed|ing)\b", re.I)),
    ("WFH", re.compile(r"\bwfh\b", re.I)),
)

app = FastAPI(title="Rebooking Discovery Engine v2")


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


class AnalyzeRequest(BaseModel):
    text: str = Field(..., max_length=2000)
    provider: str = Field(default="auto")


def _load_runtime_insights():
    return load_extractions(ROOT / "extracted_insights.csv")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "frontend_exists": (FRONTEND_DIR / "index.html").exists(),
        "corpus_exists": (ROOT / "corpus.csv").exists(),
        "insights_exists": (ROOT / "extracted_insights.csv").exists(),
    }


@app.get("/")
def serve_index() -> HTMLResponse:
    index_file = FRONTEND_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="frontend/index.html not found")
    return HTMLResponse(
        content=index_file.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/bootstrap")
def get_bootstrap() -> dict[str, Any]:
    """Return all precomputed v2 discovery data in one payload for instant tab switching."""
    corpus = load_corpus(ROOT / "corpus.csv")
    insights = _load_runtime_insights()
    corpus_text_by_id = {c.id: c.text for c in corpus}
    core_consumer, _ = filter_core_consumer(insights, corpus_text_by_id)

    if not (DATA_DIR / "sources.json").exists() and corpus and insights:
        try:
            export_static_data_bundle(
                corpus_path=ROOT / "corpus.csv",
                insights_path=ROOT / "extracted_insights.csv",
                compliance_path=ROOT / "compliance_log.csv",
                golden_set_path=ROOT / "golden_set.csv",
                out_dir=DATA_DIR,
            )
        except OSError:
            pass

    skeptic_rows = run_skeptic_pass(core_consumer)
    verdict_map = {r["theme_id"]: r["verdict"] for r in skeptic_rows}
    opportunities = compute_opportunity_matrix(insights, skeptic_verdicts=verdict_map, corpus_text_by_id=corpus_text_by_id)
    cuts = compute_cuts(insights, corpus_text_by_id=corpus_text_by_id)
    summary = summarize_bias_and_signals(insights, corpus_text_by_id=corpus_text_by_id)
    golden_eval = evaluate_golden_set(ROOT / "golden_set.csv")

    sources_list: list[dict[str, Any]] = []
    sources_path = DATA_DIR / "sources.json"
    if sources_path.exists():
        sources_list = json.loads(sources_path.read_text(encoding="utf-8")).get("sources", [])

    # Build clickable verbatim quotes per theme (core categories only; InstaHelp excluded)
    theme_quotes: dict[str, list[dict[str, str]]] = {}
    for item in core_consumer:
        if not item.quote_verified or not item.evidence_quote:
            continue
        bucket = theme_quotes.setdefault(item.opportunity_theme, [])
        if len(bucket) < 8:
            bucket.append(
                {
                    "item_id": item.item_id,
                    "source": item.source_name,
                    "star_rating": item.star_rating or "unrated",
                    "date": item.date or "",
                    "quote": item.evidence_quote,
                }
            )

    # Precompute verified answers to all 8 discovery questions from the brief (core categories only)
    all_8_answers = [
        asdict(answer_question(label, insights, corpus_text_by_id=corpus_text_by_id))
        for _qid, label in CANONICAL_QUESTIONS
    ]

    # Latest review date in corpus for "last run date" display
    dates = sorted({c.date for c in corpus if c.date})
    last_updated = dates[-1] if dates else "2026-12-05"

    return {
        "data_mode": "real" if len(corpus) > 0 else "sample",
        "last_updated": last_updated,
        "canonical_questions": [{"id": qid, "label": label} for qid, label in CANONICAL_QUESTIONS],
        "all_8_answers": all_8_answers,
        "theme_quotes": theme_quotes,
        "summary": summary,
        "opportunities": [r.to_dict() for r in opportunities],
        "cuts": cuts,
        "sources": sources_list,
        "need_cycle_table": NEED_CYCLE_TABLE,
        "skeptic": skeptic_rows,
        "golden_set": golden_eval,
        "prompt_versions": PROMPT_HISTORY,
        "theme_labels": THEME_LABELS,
    }


@app.post("/api/ask")
def post_ask(req: AskRequest) -> dict[str, Any]:
    """Deterministic Ask endpoint: all counts, Wilson 95% CIs, and verified quotes computed in code (InstaHelp excluded)."""
    corpus = load_corpus(ROOT / "corpus.csv")
    insights = _load_runtime_insights()
    corpus_text_by_id = {c.id: c.text for c in corpus}
    ans = answer_question(req.question, insights, corpus_text_by_id=corpus_text_by_id)
    return asdict(ans)


@app.post("/api/analyze")
def post_analyze(req: AnalyzeRequest) -> dict[str, Any]:
    """Analyze a pasted public review or post (20-2,000 chars). Pasted text is never stored."""
    cleaned = (req.text or "").strip()
    if not cleaned:
        return {"state": "empty"}
    if len(cleaned) < 20:
        return {
            "state": "short",
            "message": "Add at least a sentence. Paste a review or post of 20 characters or more.",
        }

    item = normalize_item(
        source_id="LIVE",
        source_name="Live Post Analysis",
        text=cleaned,
        item_type="live_post",
        collection_method="interactive",
        min_text_length=20,
    )
    if item is None:
        return {
            "state": "short",
            "message": "Add at least a sentence. Paste a review or post of 20 characters or more.",
        }

    try:
        res = extract_single_item(item, provider=req.provider)
    except Exception:
        res = extract_single_item(item, provider="baseline")

    matched_cues = [label for label, pat in SEGMENT_CUE_PATTERNS if pat.search(item.text)]

    return {
        "state": "populated",
        "sanitized_text": item.text,
        "matched_cues": matched_cues,
        "segment_fit": res.segment_fit,
        "category": res.service_category,
        "household_type": res.household_type,
        "who_turned_to": res.who_turned_to,
        "outcome": res.outcome,
        "trigger": res.trigger,
        "theme_id": res.opportunity_theme,
        "theme_label": THEME_LABELS.get(res.opportunity_theme, res.opportunity_theme),
        "post_booking_expectation": res.post_booking_expectation,
        "unmet_need": res.unmet_need,
        "quote_verified": res.quote_verified,
        "evidence_quote": res.evidence_quote if res.quote_verified else "",
        "provider": res.extractor_provider,
        "prompt_version": res.prompt_version,
        "confidence": res.confidence,
    }


@app.get("/api/export-evidence")
def get_export_evidence() -> PlainTextResponse:
    """Download AI_Evidence_Log.md as Markdown for pasting into the shared Google Doc."""
    static_md = ROOT / "AI_Evidence_Log.md"
    try:
        md = generate_ai_evidence_log(
            corpus_path=ROOT / "corpus.csv",
            insights_path=ROOT / "extracted_insights.csv",
            golden_set_path=ROOT / "golden_set.csv",
            output_path=Path("/tmp/AI_Evidence_Log.md") if not static_md.parent.exists() else static_md,
        )
    except OSError:
        md = static_md.read_text(encoding="utf-8") if static_md.exists() else "# AI Evidence Log\n"
    return PlainTextResponse(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="AI_Evidence_Log.md"'},
    )
