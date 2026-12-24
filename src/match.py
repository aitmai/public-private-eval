"""Suggest candidate public comps for a private company: a ranked shortlist
with a visible score breakdown. Never feeds the valuation engine directly --
the user reviews it and copies picks into the company YAML's `comps:` list.
See CLAUDE.md section 3.
"""
from __future__ import annotations

import math

from src.fetch import fetch_tickers, fetch_universe
from src.metrics import enrich_universe

SECTOR_WEIGHT = 2.0
BUSINESS_MODEL_WEIGHT = 1.0
GROWTH_TIEBREAK_WEIGHT = 0.5


def _revenue_scale_score(private_revenue: float | None, comp_revenue: float | None) -> float | None:
    """1.0 = same order of magnitude, decaying with log-distance. Deliberately
    unbounded-but-decaying rather than a hard cutoff -- a $5M and $50M ARR
    company are still more comparable than a $5M and $5B one."""
    if not private_revenue or not comp_revenue or private_revenue <= 0 or comp_revenue <= 0:
        return None
    distance = abs(math.log10(comp_revenue) - math.log10(private_revenue))
    return 1 / (1 + distance)


def _growth_proximity_score(private_growth: float | None, comp_growth: float | None) -> float | None:
    if private_growth is None or comp_growth is None:
        return None
    return 1 / (1 + abs(comp_growth - private_growth))


def resolve_target(company: dict, universe_comps: list[dict], target: str = "") -> dict | None:
    """Find the comp to use as a growth/exit target, defaulting to the first
    candidate. A company's own comps are valid targets even when they are not
    part of the peer universe, so those are fetched individually."""
    own_comps = [t.upper() for t in company.get("comps") or []]
    candidates = own_comps or [c["ticker"] for c in universe_comps]
    target = (target or (candidates[0] if candidates else "")).upper()

    for c in universe_comps:
        if c["ticker"] == target:
            return c
    if target in own_comps:
        return enrich_universe(fetch_tickers([target]))[0]
    return None


def suggest_comps(company: dict, universe_name: str = "saas", top_n: int = 5) -> list[dict]:
    comps = enrich_universe(fetch_universe(universe_name))

    sector = company.get("sector")
    business_model = company.get("business_model")
    private_revenue = company.get("arr")
    private_growth = company.get("revenue_growth")

    candidates = [c for c in comps if c.get("sector") == sector] if sector else list(comps)
    fallback_used = False
    if sector and not candidates:
        candidates = list(comps)
        fallback_used = True

    ranked = []
    for c in candidates:
        if c.get("unavailable"):
            continue
        revenue_score = _revenue_scale_score(private_revenue, c.get("revenue_ttm"))
        growth_score = _growth_proximity_score(private_growth, c.get("revenue_growth"))

        score = 0.0
        reasons = []
        if sector and c.get("sector") == sector:
            score += SECTOR_WEIGHT
            reasons.append(f"sector match ({sector})")
        if business_model and c.get("business_model") == business_model:
            score += BUSINESS_MODEL_WEIGHT
            reasons.append(f"business model match ({business_model})")
        if revenue_score is not None:
            score += revenue_score
            reasons.append(f"revenue-scale proximity ({revenue_score:.2f})")
        if growth_score is not None:
            score += growth_score * GROWTH_TIEBREAK_WEIGHT
            reasons.append(f"growth-rate proximity ({growth_score:.2f})")

        ranked.append(
            {
                "ticker": c["ticker"],
                "name": c.get("name"),
                "score": round(score, 3),
                "reasons": reasons,
                "sector": c.get("sector"),
                "business_model": c.get("business_model"),
                "revenue_ttm": c.get("revenue_ttm"),
                "revenue_growth": c.get("revenue_growth"),
            }
        )

    ranked.sort(key=lambda r: r["score"], reverse=True)
    result = ranked[:top_n]
    if fallback_used:
        for r in result:
            r["reasons"].insert(
                0, f"no comp in '{universe_name}' tagged sector={sector!r} -- scored against full universe"
            )
    return result
