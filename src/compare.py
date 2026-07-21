"""Side-by-side comparison across private companies and public comps --
entities as spreadsheet columns, metrics as rows -- plus a quarterly revenue
breakdown for whichever selected entities have real quarterly history.

Private companies in this tool are a single current snapshot (see
CLAUDE.md) -- there's no stored history to compare "by quarter". Public
tickers do have real quarterly revenue via yfinance (~5 quarters), so the
quarterly table only ever includes those.
"""
from __future__ import annotations

from src.cohort import compute_retention
from src.metrics import enrich_comp
from src.valuation import evaluate


def private_snapshot(slug: str, company: dict, comps: list[dict]) -> dict:
    result = evaluate(company, comps) if comps else {}
    retention = compute_retention(company.get("arr_bridge") or {}) if company.get("arr_bridge") else {}
    last_round = company.get("last_round") or {}

    valuation_range = None
    if result.get("implied_valuation_low") is not None:
        valuation_range = (result["implied_valuation_low"], result["implied_valuation_high"])

    return {
        "id": slug,
        "label": company.get("name", slug),
        "kind": "private",
        "revenue": company.get("arr"),
        "growth": company.get("revenue_growth"),
        "gross_margin": company.get("gross_margin"),
        "fcf_margin": company.get("fcf_margin"),
        "multiple": result.get("implied_multiple"),
        "rule_of_40": result.get("rule_of_40"),
        "nrr": retention.get("nrr"),
        "grr": retention.get("grr"),
        "valuation_range": valuation_range,
        "last_round_valuation": last_round.get("valuation"),
        "market_cap": None,
    }


def public_snapshot(comp: dict) -> dict:
    c = enrich_comp(comp)
    return {
        "id": c["ticker"],
        "label": f"{c['ticker']} ({c.get('name') or ''})".strip(),
        "kind": "public",
        "revenue": c.get("revenue_ttm"),
        "growth": c.get("revenue_growth"),
        "gross_margin": c.get("gross_margin"),
        "fcf_margin": c.get("fcf_margin"),
        "multiple": c.get("ev_revenue"),
        "rule_of_40": c.get("rule_of_40"),
        "nrr": None,
        "grr": None,
        "valuation_range": None,
        "last_round_valuation": None,
        "market_cap": c.get("market_cap"),
    }


def _calendar_quarter(date_str: str) -> str:
    """Bucket a fiscal period-end date into a calendar quarter label.

    Companies don't share a fiscal calendar (e.g. CrowdStrike's fiscal year
    ends January 31, Datadog's ends December 31) -- their period-end dates
    are offset by roughly a month, so joining on the literal date would
    silently line up different quarters as if they matched. This buckets by
    the period-end date's calendar quarter instead, an approximation stated
    here rather than presented as exact.
    """
    year, month, _ = date_str.split("-")
    q = (int(month) - 1) // 3 + 1
    return f"{year}-Q{q}"


def quarterly_table(public_rows: list[dict], raw_public_comps: list[dict]) -> dict:
    """raw_public_comps: the un-enriched fetched dicts (need quarterly_revenue)."""
    by_ticker = {c["ticker"]: (c.get("quarterly_revenue") or {}) for c in raw_public_comps}
    tickers = [r["id"] for r in public_rows]

    # bucket each ticker's quarterly points by calendar quarter
    bucketed: dict[str, dict[str, float]] = {}
    for ticker, qr in by_ticker.items():
        for date, value in qr.items():
            bucket = _calendar_quarter(date)
            bucketed.setdefault(bucket, {})[ticker] = value

    rows = []
    for bucket in sorted(bucketed.keys()):
        # keyed "by_ticker", not "values" -- `values` collides with dict's
        # own built-in .values() method under Jinja's attribute lookup
        # (row.values resolves to the bound method, not this key), which
        # fails silently until formatted. A real bug hit during build.
        by_ticker_values = {t: bucketed[bucket].get(t) for t in tickers}
        present = [v for v in by_ticker_values.values() if v is not None]
        if not present:
            continue
        rows.append({"date": bucket, "by_ticker": by_ticker_values, "total": sum(present)})

    # flag when tickers don't share a fiscal calendar, so the UI can warn
    # that quarter boundaries are approximate rather than exact matches
    latest_months = {qr_dates.split("-")[1] for qr in by_ticker.values() if qr for qr_dates in [max(qr.keys())]}
    approximate = len(latest_months) > 1

    return {"tickers": tickers, "rows": rows, "approximate": approximate}
