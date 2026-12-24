"""Derived metrics for public comps: margins, Rule of 40, growth-adjusted
multiple regression, percentile ranking."""
from __future__ import annotations

import numpy as np

MIN_REGRESSION_COMPS = 5


def enrich_comp(comp: dict) -> dict:
    """Add derived fields to a fetched comp dict.

    Leaves a field as None (never estimated) if the inputs it needs are
    missing, so downstream code can flag rather than silently guess.
    """
    c = dict(comp)

    revenue = c.get("revenue_ttm")
    ev = c.get("enterprise_value")
    fcf = c.get("free_cashflow")
    growth = c.get("revenue_growth")
    op_margin = c.get("operating_margin")

    c["ev_revenue"] = (ev / revenue) if (ev and revenue) else None
    c["fcf_margin"] = (fcf / revenue) if (fcf and revenue) else None

    # Rule of 40 wants growth% + a profitability measure; prefer FCF margin,
    # fall back to operating margin if FCF isn't available for this ticker.
    profitability = c["fcf_margin"] if c["fcf_margin"] is not None else op_margin
    c["profitability_margin"] = profitability
    if growth is not None and profitability is not None:
        c["rule_of_40"] = (growth * 100) + (profitability * 100)
    else:
        c["rule_of_40"] = None

    return c


def enrich_universe(comps: list[dict]) -> list[dict]:
    return [enrich_comp(c) for c in comps]


def fit_multiple_regression(comps: list[dict]) -> dict:
    """Fit EV/Revenue ~ a + b*growth + c*profitability_margin across a comp set.

    This is the growth-adjusted multiple: instead of a flat peer-average
    EV/Revenue, the implied multiple depends on where a company sits on
    growth and profitability. Returns R^2 and n alongside the coefficients
    so the caller can judge fit quality instead of trusting it blindly.
    """
    rows = []
    for c in comps:
        if (
            c.get("ev_revenue") is not None
            and c.get("revenue_growth") is not None
            and c.get("profitability_margin") is not None
        ):
            rows.append((c["revenue_growth"], c["profitability_margin"], c["ev_revenue"]))

    # 3 free parameters (intercept, growth, margin) means n==3 is exactly
    # determined -- R^2 is guaranteed to be 1.0 regardless of fit quality,
    # which is a misleading number to show, not a good fit. Require at
    # least one degree of freedom.
    if len(rows) < MIN_REGRESSION_COMPS:
        return {
            "intercept": None,
            "growth_coef": None,
            "margin_coef": None,
            "r2": None,
            "n": len(rows),
            "min_n": MIN_REGRESSION_COMPS,
        }

    x = np.array([[1.0, g, m] for g, m, _ in rows])
    y = np.array([ev for _, _, ev in rows])

    coefs, _residuals, _rank, _sv = np.linalg.lstsq(x, y, rcond=None)
    intercept, growth_coef, margin_coef = coefs

    y_pred = x @ coefs
    ss_res = float(np.sum((y - y_pred) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None

    return {
        "intercept": float(intercept),
        "growth_coef": float(growth_coef),
        "margin_coef": float(margin_coef),
        "r2": r2,
        "n": len(rows),
    }


def apply_regression(fit: dict, growth: float, margin: float) -> float | None:
    if fit.get("intercept") is None:
        return None
    return fit["intercept"] + fit["growth_coef"] * growth + fit["margin_coef"] * margin


def in_observed_range(comps: list[dict], field: str, value: float) -> bool | None:
    """Is `value` inside the range actually observed in the comp set for `field`?

    Regression fits extrapolate silently past their training data. This flags
    when a private company's growth/margin falls outside what any comp
    actually showed, so the caller can surface an extrapolation warning
    instead of presenting an out-of-range implied multiple as solid.
    """
    values = [c[field] for c in comps if c.get(field) is not None]
    if not values:
        return None
    return min(values) <= value <= max(values)


def percentile_rank(comps: list[dict], field: str, value: float) -> float | None:
    """Where would `value` rank (0-100) among comps on `field`?"""
    values = [c[field] for c in comps if c.get(field) is not None]
    if not values:
        return None
    below = sum(1 for v in values if v <= value)
    return 100.0 * below / len(values)
