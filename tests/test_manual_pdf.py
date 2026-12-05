"""Unit tests for manual CSV importer and PyMuPDF PDF chunk extractor."""

from __future__ import annotations

import csv
from pathlib import Path

import pymupdf

from collector.config import load_config
from collector.manual import collect_manual_imports
from collector.models import CORPUS_COLUMNS
from collector.pdf_extract import chunk_words, collect_pdf_documents


def test_collect_manual_imports_validates_tags_and_strips_pii(tmp_path: Path) -> None:
    csv_file = tmp_path / "manual_import.csv"
    with csv_file.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CORPUS_COLUMNS)
        writer.writeheader()
        writer.writerow(
            {
                "id": "",
                "source_id": "S05",
                "source_name": "Trustpilot",
                "url": "https://www.trustpilot.com/reviews/example",
                "date": "2026-05-10",
                "city_hint": "pune",
                "star_rating": "2",
                "text": "Urban Company deep cleaning for my bachelor flat was rushed. Mail me test@example.com.",
                "language_hint": "",
                "item_type": "complaint",
                "uc_mentioned": "",
                "collection_method": "wrong_value_overridden",
                "collected_at": "",
            }
        )
        writer.writerow(
            {
                "id": "",
                "source_id": "S05",
                "source_name": "Trustpilot",
                "url": "",
                "date": "",
                "city_hint": "",
                "star_rating": "1",
                "text": "Too short",
                "language_hint": "",
                "item_type": "complaint",
                "uc_mentioned": "",
                "collection_method": "",
                "collected_at": "",
            }
        )

    cfg = load_config("config.yaml")
    items, logs = collect_manual_imports(cfg, input_path=csv_file)

    assert len(items) == 1
    assert items[0].collection_method == "manual"
    assert items[0].uc_mentioned is True
    assert "test@example.com" not in items[0].text
    assert logs[0].items_fetched == 2
    assert logs[0].items_kept == 1


def test_collect_pdf_documents_extracts_and_chunks_with_page_numbers(tmp_path: Path) -> None:
    pdf_path = tmp_path / "uc_shareholder_letter.pdf"
    doc = pymupdf.open()
    page1 = doc.new_page()
    long_text = " ".join(["Urban Company repeat customer retention in India metro cities."] * 40)
    page1.insert_textbox(pymupdf.Rect(50, 50, 550, 780), long_text, fontsize=9)
    doc.save(pdf_path)
    doc.close()

    cfg = load_config("config.yaml")
    cfg.pdf.chunk_words = 100
    items, logs = collect_pdf_documents(cfg, input_dir=tmp_path)

    assert len(items) >= 2
    assert all(i.item_type == "document_chunk" for i in items)
    assert all(i.source_id == "S07" for i in items)
    assert all(i.url == "uc_shareholder_letter.pdf#page=1" for i in items)
    assert len(logs) == 1
    assert logs[0].items_kept == len(items)
    assert len(chunk_words("one two three four five", words_per_chunk=2)) == 3
