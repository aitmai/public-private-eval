"""S&P 500 constituent list: name/ticker/sector metadata for browsing and
searching -- not financials. Fetched from Wikipedia's maintained list (public
reference data, not scraped per-request -- cached locally like everything
else in data/cache/). Used to let a user find candidate public comps by name
or GICS sector without needing per-ticker financial data up front.
"""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
CACHE_PATH = ROOT / "data" / "cache" / "sp500.json"
WIKIPEDIA_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
DEFAULT_MAX_AGE_HOURS = 7 * 24  # constituent list changes rarely

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; public-private-eval/1.0)"}


def _fetch_from_wikipedia() -> list[dict]:
    resp = requests.get(WIKIPEDIA_URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    df = pd.read_html(io.StringIO(resp.text))[0]
    df = df.rename(
        columns={
            "Symbol": "ticker",
            "Security": "name",
            "GICS Sector": "sector",
            "GICS Sub-Industry": "sub_industry",
        }
    )[["ticker", "name", "sector", "sub_industry"]]
    df["ticker"] = df["ticker"].str.replace(".", "-", regex=False)  # yfinance uses BRK-B, not BRK.B
    return df.to_dict("records")


def load_sp500(max_age_hours: float = DEFAULT_MAX_AGE_HOURS, force: bool = False) -> list[dict]:
    if not force and CACHE_PATH.exists():
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            cached = json.load(f)
        age_hours = (time.time() - cached.get("fetched_at", 0)) / 3600
        if age_hours <= max_age_hours:
            return cached["companies"]

    companies = _fetch_from_wikipedia()
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": time.time(), "companies": companies}, f, indent=2)
    return companies


def list_sectors(companies: list[dict] | None = None) -> list[str]:
    companies = companies if companies is not None else load_sp500()
    return sorted({c["sector"] for c in companies if c.get("sector")})


def search(companies: list[dict] | None = None, query: str = "", sector: str = "") -> list[dict]:
    companies = companies if companies is not None else load_sp500()
    query = query.strip().lower()
    results = companies
    if sector:
        results = [c for c in results if c.get("sector") == sector]
    if query:
        results = [
            c for c in results
            if query in c.get("ticker", "").lower() or query in c.get("name", "").lower()
        ]
    return results
