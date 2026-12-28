"""Benchmark a private company against a public comp set: implied multiple,
implied valuation range, Rule of 40 scorecard, last-round flag.

Every assumption that isn't derived from data (the private-market discount
band) is a function parameter with a visible default, not a hardcoded
constant buried in the math.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from src.metrics import (
    apply_regression,
    enrich_universe,
    fit_multiple_regression,
    in_observed_range,
    percentile_rank,
)

ROOT = Path(__file__).resolve().parent.parent
COMPANIES_DIR = ROOT / "companies"

# Private companies trade below public comps for liquidity/risk reasons.
# Configurable band, not a fixed number — see CLAUDE.md §4.
DEFAULT_DISCOUNT_LOW = 0.20
DEFAULT_DISCOUNT_HIGH = 0.40

# Below this leave-one-out R^2, the regression misses more than half of the
# variation in multiples among comps it hasn't seen. A judgment call.
MIN_RELIABLE_CV_R2 = 0.50


def load_company(name: str) -> dict:
    path = COMPANIES_DIR / f"{name}.yaml"
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def private_profitability_margin(company: dict) -> float | None:
    return company.get("fcf_margin")


def evaluate(
    company: dict,
    comps: list[dict],
    discount_low: float = DEFAULT_DISCOUNT_LOW,
    discount_high: float = DEFAULT_DISCOUNT_HIGH,
) -> dict:
    """Return the full comparison result for a private company against a
    (already-fetched, already-enriched) comp set."""
    comps = enrich_universe(comps)
    fit = fit_multiple_regression(comps)

    growth = company.get("revenue_growth")
    margin = private_profitability_margin(company)
    revenue = company.get("arr")

    implied_multiple = None
    if growth is not None and margin is not None:
        implied_multiple = apply_regression(fit, growth, margin)

    warnings = []
    if fit["cv_r2"] is not None and fit["cv_r2"] < MIN_RELIABLE_CV_R2:
        warnings.append(
            f"regression predicts unseen comps poorly (leave-one-out R²={fit['cv_r2']:.2f}, "
            f"typical miss {fit['cv_mae']:.1f}x revenue) — treat the implied multiple as a rough guide"
        )
    if growth is not None and in_observed_range(comps, "revenue_growth", growth) is False:
        warnings.append(
            f"growth rate {growth:.0%} is outside the range observed in the comp set — "
            "implied multiple is extrapolated, not interpolated"
        )
    if margin is not None and in_observed_range(comps, "profitability_margin", margin) is False:
        warnings.append(
            f"margin {margin:.0%} is outside the range observed in the comp set — "
            "implied multiple is extrapolated, not interpolated"
        )

    implied_valuation_low = implied_valuation_high = None
    if implied_multiple is not None and revenue:
        public_implied_ev = implied_multiple * revenue
        implied_valuation_low = public_implied_ev * (1 - discount_high)
        implied_valuation_high = public_implied_ev * (1 - discount_low)

    rule_of_40 = None
    if growth is not None and margin is not None:
        rule_of_40 = (growth * 100) + (margin * 100)

    percentiles = {
        "growth": percentile_rank(comps, "revenue_growth", growth) if growth is not None else None,
        "margin": percentile_rank(comps, "profitability_margin", margin) if margin is not None else None,
        "rule_of_40": percentile_rank(comps, "rule_of_40", rule_of_40) if rule_of_40 is not None else None,
    }

    last_round_flag = None
    last_round = company.get("last_round") or {}
    last_round_valuation = last_round.get("valuation")
    if last_round_valuation and implied_valuation_low is not None and implied_valuation_high is not None:
        if last_round_valuation < implied_valuation_low:
            last_round_flag = "last round priced below public-implied range (potentially undervalued)"
        elif last_round_valuation > implied_valuation_high:
            last_round_flag = "last round priced above public-implied range (potentially rich)"
        else:
            last_round_flag = "last round priced within public-implied range"

    return {
        "fit": fit,
        "implied_multiple": implied_multiple,
        "implied_valuation_low": implied_valuation_low,
        "implied_valuation_high": implied_valuation_high,
        "discount_band": (discount_low, discount_high),
        "warnings": warnings,
        "rule_of_40": rule_of_40,
        "percentiles": percentiles,
        "last_round_flag": last_round_flag,
        "comps": comps,
    }
