"""Precedent Transactions Analysis: average/median EV/Revenue multiple from
a manually-maintained deal list (comps/precedent_deals.yaml), applied to a
private company's revenue.

There is no free, reliable API for historical M&A deal terms -- unlike
public-company financials, this can't be fetched. Deals must be entered by
hand from disclosed terms. If the list is empty, this says so rather than
fabricating a plausible-looking multiple.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEALS_PATH = ROOT / "comps" / "precedent_deals.yaml"


def load_deals(sector: str | None = None) -> list[dict]:
    with open(DEALS_PATH, "r", encoding="utf-8") as f:
        deals = yaml.safe_load(f) or []
    if sector:
        deals = [d for d in deals if d.get("sector") == sector]
    return deals


def _multiple(deal: dict) -> float | None:
    ev = deal.get("deal_ev")
    rev = deal.get("target_revenue_at_deal")
    if ev and rev and rev > 0:
        return ev / rev
    return None


def analyze(company: dict, sector: str | None = None) -> dict:
    sector = sector if sector is not None else company.get("sector")
    deals = load_deals(sector)
    multiples = [(d, m) for d in deals for m in [_multiple(d)] if m is not None]

    if not multiples:
        return {
            "deals": [],
            "n": 0,
            "avg_multiple": None,
            "median_multiple": None,
            "implied_valuation": None,
            "missing": [f"no precedent deals on file for sector={sector!r} -- add some to comps/precedent_deals.yaml"],
        }

    values = sorted(m for _, m in multiples)
    avg_multiple = sum(values) / len(values)
    mid = len(values) // 2
    median_multiple = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2

    revenue = company.get("arr")
    implied_valuation = revenue * median_multiple if revenue else None

    return {
        "deals": [{"target": d.get("target"), "acquirer": d.get("acquirer"), "date": d.get("date"), "multiple": m} for d, m in multiples],
        "n": len(values),
        "avg_multiple": avg_multiple,
        "median_multiple": median_multiple,
        "implied_valuation": implied_valuation,
        "missing": [],
    }
