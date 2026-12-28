"""Growth trajectory projection: given a target public comp's revenue as a
milestone, project how long the private company would take to reach it --
under a baseline decay curve fit empirically across the comp universe, and
under an explicitly separate AI-accelerated growth scenario.

yfinance's free tier only exposes ~4-5 periods of history per ticker, nowhere
near enough to fit one company's own small-to-large growth-decay curve. So
instead we pool (revenue, growth) observations across every comp in the
universe -- each comp's current point, plus one point per YoY step in its
available annual history -- into a single cross-sectional panel, and fit the
decay curve on that. See CLAUDE.md section 5.
"""
from __future__ import annotations

import math

import numpy as np

MAX_YEARS = 25
MIN_GROWTH_FLOOR = 0.02
DEFAULT_AI_ACCEL = 0.30  # growth rate at every revenue level is this much higher than baseline


def build_growth_decay_panel(comps: list[dict]) -> list[tuple[float, float]]:
    """Pool (revenue_level, growth_rate) observations across every comp."""
    panel: list[tuple[float, float]] = []
    for c in comps:
        if c.get("revenue_ttm") and c.get("revenue_growth") is not None:
            panel.append((c["revenue_ttm"], c["revenue_growth"]))

        annual = c.get("annual_revenue") or {}
        years = sorted(annual.keys())
        for prev_year, this_year in zip(years, years[1:]):
            prev_rev, this_rev = annual[prev_year], annual[this_year]
            if prev_rev and prev_rev > 0:
                growth = (this_rev / prev_rev) - 1
                panel.append((this_rev, growth))
    return panel


def fit_decay_curve(panel: list[tuple[float, float]]) -> dict:
    """Fit growth ~ a + b*log10(revenue) across the pooled panel (b is
    expected negative: growth decays as revenue scales). Returns the fit
    plus the observed revenue range, so callers can flag when a projection
    runs past what any comp actually showed.
    """
    if len(panel) < 4:
        return {"a": None, "b": None, "min_revenue": None, "max_revenue": None, "n": len(panel), "plausible": None}

    log_rev = np.array([math.log10(r) for r, _ in panel])
    growth = np.array([g for _, g in panel])
    b, a = np.polyfit(log_rev, growth, 1)

    revenues = [r for r, _ in panel]
    return {
        "a": float(a),
        "b": float(b),
        "min_revenue": min(revenues),
        "max_revenue": max(revenues),
        "n": len(panel),
        "plausible": bool(b < 0),
    }


def curve_growth_at(fit: dict, revenue: float) -> float | None:
    if fit.get("a") is None or revenue <= 0:
        return None
    return fit["a"] + fit["b"] * math.log10(revenue)


def _years_to_reach(target: float, year: int, previous_revenue: float, revenue: float) -> float:
    """When `target` was crossed during `year`, as a fraction of years.

    Revenue compounds at a constant rate within a projected year, so the
    crossing point is found on a log scale rather than a straight line.
    """
    return year - 1 + math.log(target / previous_revenue) / math.log(revenue / previous_revenue)


def project_trajectory(
    start_revenue: float,
    start_growth: float,
    target_revenue: float,
    fit: dict,
    ai_accel: float = 0.0,
    max_years: int = MAX_YEARS,
) -> dict:
    """Project revenue forward year by year.

    Anchors to the company's *actual* current growth rather than snapping
    straight to the curve's raw value at start_revenue (which could jump the
    growth rate on day one) -- carries the gap between actual and
    curve-predicted growth forward as a constant offset, so the company's
    own momentum decays at the market's empirical rate rather than being
    overridden by it.

    ai_accel > 0 boosts growth at every revenue level relative to baseline --
    a transparent, user-set scenario assumption, not something derived from
    data (see Conventions: no fabricated figures). Pass 0.0 for baseline.

    years_to_parity is fractional. It is the hold period behind IRR, and
    rounding it up to a whole year understates IRR by a different amount for
    every target. It is 0.0 if the company is already at the target.
    """
    curve_growth_at_start = curve_growth_at(fit, start_revenue)
    offset = (start_growth - curve_growth_at_start) if curve_growth_at_start is not None else 0.0

    revenue = start_revenue
    growth = start_growth
    path = [(0, revenue, growth)]
    years_to_parity = 0.0 if start_revenue >= target_revenue else None

    for year in range(1, max_years + 1):
        previous_revenue = revenue
        revenue = revenue * (1 + growth)
        curve_g = curve_growth_at(fit, revenue)
        if curve_g is None:
            growth = max(growth, MIN_GROWTH_FLOOR)
        else:
            growth = max((curve_g + offset) * (1 + ai_accel), MIN_GROWTH_FLOOR)
        path.append((year, revenue, growth))
        if years_to_parity is None and revenue >= target_revenue:
            years_to_parity = _years_to_reach(target_revenue, year, previous_revenue, revenue)

    # Two distinct extrapolation risks: projecting *up* past the highest
    # revenue any comp actually showed, and starting *down* below the lowest
    # revenue any comp actually showed. The panel here is public-company
    # data (yfinance's free tier can't reach further back than ~4 years),
    # so it's almost always skewed toward already-large companies -- a
    # private company's starting ARR is often well below that floor. That's
    # the more severe of the two risks and worth flagging just as loudly.
    extrapolated_above = fit.get("max_revenue") is not None and target_revenue > fit["max_revenue"]
    extrapolated_below = fit.get("min_revenue") is not None and start_revenue < fit["min_revenue"]

    return {
        "path": path,
        "years_to_parity": years_to_parity,
        "target_revenue": target_revenue,
        "extrapolated_above_comp_data": extrapolated_above,
        "extrapolated_below_comp_data": extrapolated_below,
    }


def project_both_scenarios(
    start_revenue: float,
    start_growth: float,
    target_revenue: float,
    comps: list[dict],
    ai_accel: float = DEFAULT_AI_ACCEL,
) -> dict:
    """Convenience wrapper: fit the panel once, project baseline + AI-accelerated."""
    panel = build_growth_decay_panel(comps)
    fit = fit_decay_curve(panel)
    baseline = project_trajectory(start_revenue, start_growth, target_revenue, fit, ai_accel=0.0)
    accelerated = project_trajectory(start_revenue, start_growth, target_revenue, fit, ai_accel=ai_accel)
    return {"fit": fit, "baseline": baseline, "accelerated": accelerated, "ai_accel": ai_accel}
