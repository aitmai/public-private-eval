"""Pull public company financials via yfinance, with local caching."""
from __future__ import annotations

import json
import time
from pathlib import Path

import yaml
import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "data" / "cache"
COMPS_DIR = ROOT / "comps"

DEFAULT_MAX_AGE_HOURS = 24


def load_universe(name: str) -> list[dict]:
    """Load a peer-universe definition from comps/<name>.yaml.

    Expected shape:
      - ticker: DDOG
        sector: observability
        business_model: subscription
    """
    path = COMPS_DIR / f"{name}.yaml"
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or []
    return data


def _cache_path(ticker: str) -> Path:
    return CACHE_DIR / f"{ticker.upper()}.json"


def _load_cache(ticker: str, max_age_hours: float) -> dict | None:
    path = _cache_path(ticker)
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        cached = json.load(f)
    age_hours = (time.time() - cached.get("fetched_at", 0)) / 3600
    if age_hours > max_age_hours:
        return None
    return cached


def _save_cache(ticker: str, data: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(_cache_path(ticker), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def fetch_comp(ticker: str, max_age_hours: float = DEFAULT_MAX_AGE_HOURS, force: bool = False) -> dict:
    """Fetch (or load cached) financials for one public ticker.

    Returns a dict with market cap, enterprise value, TTM revenue, margins,
    cash/debt, and a quarterly revenue history (oldest to newest) used for
    growth-decay curve fitting.
    """
    if not force:
        cached = _load_cache(ticker, max_age_hours)
        if cached is not None:
            return cached

    t = yf.Ticker(ticker)
    info = t.info

    quarterly_revenue: dict[str, float] = {}
    try:
        qf = t.quarterly_income_stmt
        if qf is not None and "Total Revenue" in qf.index:
            series = qf.loc["Total Revenue"].dropna().sort_index()
            quarterly_revenue = {
                str(idx.date()) if hasattr(idx, "date") else str(idx): float(val)
                for idx, val in series.items()
            }
    except Exception:
        quarterly_revenue = {}

    # Annual history: yfinance's free tier caps quarterly at ~5 periods and
    # annual at ~4 — nowhere near enough to fit a single comp's own
    # small-to-large growth-decay curve. We instead pool (revenue, growth)
    # pairs across every comp in the universe (see src/growth.py), so each
    # comp only needs to contribute its available annual revenue points.
    annual_revenue: dict[str, float] = {}
    try:
        af = t.financials
        if af is not None and "Total Revenue" in af.index:
            series = af.loc["Total Revenue"].dropna().sort_index()
            annual_revenue = {
                str(idx.date()) if hasattr(idx, "date") else str(idx): float(val)
                for idx, val in series.items()
            }
    except Exception:
        annual_revenue = {}

    data = {
        "ticker": ticker.upper(),
        "name": info.get("shortName") or info.get("longName") or ticker.upper(),
        "market_cap": info.get("marketCap"),
        "enterprise_value": info.get("enterpriseValue"),
        "revenue_ttm": info.get("totalRevenue"),
        "revenue_growth": info.get("revenueGrowth"),
        "gross_margin": info.get("grossMargins"),
        "operating_margin": info.get("operatingMargins"),
        "free_cashflow": info.get("freeCashflow"),
        "cash": info.get("totalCash"),
        "debt": info.get("totalDebt"),
        "beta": info.get("beta"),
        "quarterly_revenue": quarterly_revenue,
        "annual_revenue": annual_revenue,
        "fetched_at": time.time(),
    }
    _save_cache(ticker, data)
    return data


def fetch_tickers(tickers: list[str], max_age_hours: float = DEFAULT_MAX_AGE_HOURS, force: bool = False) -> list[dict]:
    """Fetch an explicit list of tickers (e.g. a private company's own
    hand-picked `comps:` list), without requiring them to belong to a
    named peer-universe file."""
    return [fetch_comp(t, max_age_hours=max_age_hours, force=force) for t in tickers]


def fetch_universe(name: str, max_age_hours: float = DEFAULT_MAX_AGE_HOURS, force: bool = False) -> list[dict]:
    """Fetch all comps in a peer universe, merging in the universe's own tags."""
    universe = load_universe(name)
    results = []
    for entry in universe:
        ticker = entry["ticker"]
        comp = fetch_comp(ticker, max_age_hours=max_age_hours, force=force)
        comp["sector"] = entry.get("sector")
        comp["business_model"] = entry.get("business_model")
        results.append(comp)
    return results
