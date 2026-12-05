"""Command-line interface for Stage 2 Discovery Engine v2 (`python -m discovery`)."""

from __future__ import annotations

import argparse
import logging
from typing import Sequence

from collector.dedupe import load_corpus
from discovery.export_json import export_static_data_bundle
from discovery.extractor import load_extractions, run_extraction_pipeline
from discovery.golden_set import (
    create_golden_set_template,
    evaluate_golden_set,
    generate_ai_evidence_log,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m discovery",
        description="Stage 2 Rebooking Discovery Engine v2 CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ext = sub.add_parser("extract", help="Run Stage 2 v2 structured extraction on corpus.csv.")
    ext.add_argument("--corpus", default="corpus.csv")
    ext.add_argument("--output", default="extracted_insights.csv")
    ext.add_argument("--provider", choices=("baseline", "gemini", "groq", "auto"), default="baseline")
    ext.add_argument("--limit", type=int, default=None)
    ext.add_argument("--no-resume", action="store_true")

    g_init = sub.add_parser("golden-init", help="Create a stratified 20-item golden_set.csv.")
    g_init.add_argument("--corpus", default="corpus.csv")
    g_init.add_argument("--insights", default="extracted_insights.csv")
    g_init.add_argument("--output", default="golden_set.csv")
    g_init.add_argument("--size", type=int, default=20)
    g_init.add_argument("--overwrite", action="store_true")

    g_eval = sub.add_parser("golden-eval", help="Evaluate golden_set.csv and refresh AI_Evidence_Log.md.")
    g_eval.add_argument("--corpus", default="corpus.csv")
    g_eval.add_argument("--insights", default="extracted_insights.csv")
    g_eval.add_argument("--golden", default="golden_set.csv")
    g_eval.add_argument("--evidence-log", default="AI_Evidence_Log.md")

    bd = sub.add_parser("build-data", help="Export all 10 PRD Section 5 static JSON files to /data.")
    bd.add_argument("--corpus", default="corpus.csv")
    bd.add_argument("--insights", default="extracted_insights.csv")
    bd.add_argument("--compliance", default="compliance_log.csv")
    bd.add_argument("--golden", default="golden_set.csv")
    bd.add_argument("--out-dir", default="data")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = build_parser().parse_args(argv)

    if args.command == "extract":
        results = run_extraction_pipeline(
            corpus_path=args.corpus,
            output_path=args.output,
            provider=args.provider,
            limit=args.limit,
            resume=not args.no_resume,
        )
        print(f"Extraction saved to {args.output} ({len(results)} total rows).")
        return 0

    if args.command == "golden-init":
        corpus = load_corpus(args.corpus)
        insights = load_extractions(args.insights)
        out = create_golden_set_template(
            corpus,
            insights,
            output_path=args.output,
            sample_size=args.size,
            overwrite=args.overwrite,
        )
        print(f"Golden set template ready at: {out}")
        return 0

    if args.command == "golden-eval":
        res = evaluate_golden_set(args.golden)
        generate_ai_evidence_log(
            corpus_path=args.corpus,
            insights_path=args.insights,
            golden_set_path=args.golden,
            output_path=args.evidence_log,
        )
        print(f"Golden set evaluated: labelled={res['labelled_rows']}/{res['total_rows']}")
        print(f"Updated {args.evidence_log}")
        return 0

    if args.command == "build-data":
        written = export_static_data_bundle(
            corpus_path=args.corpus,
            insights_path=args.insights,
            compliance_path=args.compliance,
            golden_set_path=args.golden,
            out_dir=args.out_dir,
        )
        print(f"Exported {len(written)} PRD v2 JSON files to '{args.out_dir}/': {', '.join(written.keys())}")
        return 0

    return 0
