"""Three-Statement Financial Model -- scoped down deliberately.

A full three-statement model (Income Statement + Balance Sheet + Cash Flow,
linked via working capital, a capex schedule, and a debt schedule) needs data
this tool doesn't have for a private company: no balance sheet, no capex
detail, no debt terms are in companies/*.yaml, and asking a growth-equity
Associate to fabricate a working-capital schedule from an ARR number would
violate the no-fabrication rule as surely as inventing a stock price would.

So this produces a simplified forward *income-statement* view (Revenue →
Gross Profit → FCF), reusing the same revenue path as the DCF model for
consistency, and says plainly that it isn't a full three-statement model.
For public comps, the real three-statement data already exists in full via
`yfinance` (`.financials` / `.balance_sheet` / `.cashflow` on a `Ticker`) --
this only surfaces the handful of line items already pulled in fetch.py
(revenue, gross/operating margin, FCF) as a quick snapshot rather than
re-fetching everything, to avoid a second heavy data pull for a summary view.
"""
from __future__ import annotations

from src.dcf import DEFAULT_TERMINAL_FCF_MARGIN, project_fcf
from src.growth import build_growth_decay_panel, fit_decay_curve


def private_forward_pl(company: dict, universe_comps: list[dict], years: int = 5, terminal_fcf_margin: float = DEFAULT_TERMINAL_FCF_MARGIN) -> dict:
    start_revenue = company.get("arr")
    start_growth = company.get("revenue_growth")
    gross_margin = company.get("gross_margin")
    fcf_margin = company.get("fcf_margin")
    missing = [
        name
        for name, val in [("arr", start_revenue), ("revenue_growth", start_growth), ("gross_margin", gross_margin), ("fcf_margin", fcf_margin)]
        if val is None
    ]
    if missing:
        return {"rows": [], "missing": missing}

    panel = build_growth_decay_panel(universe_comps)
    fit = fit_decay_curve(panel)
    if fit.get("a") is None:
        return {"rows": [], "missing": ["not enough comp data to fit a growth curve"]}

    fcf_rows = project_fcf(start_revenue, start_growth, fit, years, fcf_margin, terminal_fcf_margin)

    rows = []
    for r in fcf_rows:
        rows.append(
            {
                "year": r["year"],
                "revenue": r["revenue"],
                "gross_profit": r["revenue"] * gross_margin,
                "fcf_margin": r["fcf_margin"],
                "fcf": r["fcf"],
            }
        )
    return {"rows": rows, "missing": []}


def public_comp_snapshot(comp: dict) -> dict:
    """What's already on hand for a public comp from fetch.py -- not a full
    statement pull, just the income-statement-adjacent figures this tool
    already fetches for comps."""
    revenue = comp.get("revenue_ttm")
    return {
        "ticker": comp.get("ticker"),
        "revenue_ttm": revenue,
        "gross_profit": revenue * comp["gross_margin"] if (revenue and comp.get("gross_margin") is not None) else None,
        "operating_income": revenue * comp["operating_margin"] if (revenue and comp.get("operating_margin") is not None) else None,
        "free_cashflow": comp.get("free_cashflow"),
        "cash": comp.get("cash"),
        "debt": comp.get("debt"),
    }
