"""Integration tests for FastAPI Stitch frontend server routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from server import app

client = TestClient(app)


def test_serves_stitch_frontend_html() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Rebooking Discovery Engine" in resp.text
    assert "Urban Company" in resp.text
    assert "Plus Jakarta Sans" in resp.text
    assert "IBM Plex Sans" in resp.text


def test_bootstrap_returns_real_corpus_and_all_sections() -> None:
    resp = client.get("/api/bootstrap")
    assert resp.status_code == 200
    data = resp.json()
    assert data["data_mode"] == "real"
    assert len(data["canonical_questions"]) == 8
    assert len(data["opportunities"]) >= 5
    assert len(data["need_cycle_table"]) >= 5
    assert "service_category" in data["cuts"]


def test_ask_endpoint_computes_verified_counts_and_quotes() -> None:
    resp = client.post(
        "/api/ask",
        json={"question": "Why did or didn't they book again, in their own words?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["n"] > 0
    assert len(data["bars"]) > 0
    assert len(data["quotes"]) > 0


def test_analyze_endpoint_handles_empty_short_and_valid_posts() -> None:
    r_empty = client.post("/api/analyze", json={"text": "   ", "provider": "baseline"})
    assert r_empty.status_code == 200
    assert r_empty.json()["state"] == "empty"

    r_short = client.post("/api/analyze", json={"text": "Too short.", "provider": "baseline"})
    assert r_short.status_code == 200
    assert r_short.json()["state"] == "short"

    r_ok = client.post(
        "/api/analyze",
        json={
            "text": "Shifted to Bangalore for my first job, share a flat with 2 flatmates. Booked UC for deep cleaning, was fine. When AC broke later I called my landlord's local guy.",
            "provider": "baseline",
        },
    )
    assert r_ok.status_code == 200
    d = r_ok.json()
    assert d["state"] == "populated"
    assert d["quote_verified"] is True
    assert "first job" in d["matched_cues"]
    assert "landlord" in d["matched_cues"]


def test_export_evidence_downloads_markdown() -> None:
    resp = client.get("/api/export-evidence")
    assert resp.status_code == 200
    assert "AI Evidence Log" in resp.text
    assert "text/markdown" in resp.headers["content-type"]
