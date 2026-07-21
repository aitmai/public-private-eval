"""Growth Equity / LBO return model: IRR and MOIC.

Deliberately thin -- it's a chain over two things this project already
computes rather than a new data pipeline: entry price comes from
valuation.py's implied range (or the last funding round), and hold period +
exit scale come from growth.py's years-to-parity projection. No leverage/debt
schedule is modeled (growth equity deals are typically all-equity or
near-so); this is a simplifying assumption, stated here rather than buried.
"""
from __future__ import annotations


def compute_returns(entry_value: float, exit_value: float, years: float, investment_amount: float | None = None) -> dict:
    """IRR/MOIC are ownership-invariant (they only depend on the ratio of
    exit to entry value), so this works whether entry_value/exit_value are
    whole-company EVs or a specific check size -- investment_amount is only
    needed to additionally show a dollar profit figure."""
    if not entry_value or entry_value <= 0 or not years or years <= 0:
        return {"moic": None, "irr": None, "exit_proceeds": None, "profit": None}

    moic = exit_value / entry_value
    irr = moic ** (1 / years) - 1

    exit_proceeds = profit = None
    if investment_amount:
        exit_proceeds = investment_amount * moic
        profit = exit_proceeds - investment_amount

    return {"moic": moic, "irr": irr, "exit_proceeds": exit_proceeds, "profit": profit}


def growth_equity_returns(
    company: dict,
    valuation_result: dict,
    growth_result: dict,
    target_comp: dict,
    entry_value: float | None = None,
    exit_multiple: float | None = None,
) -> dict:
    """Baseline + AI-accelerated IRR/MOIC, mirroring growth.py's two scenarios.

    entry_value: defaults to the midpoint of the implied valuation range from
    valuation.evaluate(); falls back to the last funding round if the
    regression couldn't fit. Override to underwrite off a different entry
    price (e.g. a specific offer).

    exit_multiple: defaults to the target comp's current EV/Revenue --
    i.e. "assume this company trades like its target peer does today."
    Override to model multiple compression/expansion at exit explicitly,
    rather than silently assuming today's multiple holds.
    """
    if entry_value is None:
        if valuation_result.get("implied_valuation_low") is not None:
            entry_value = (valuation_result["implied_valuation_low"] + valuation_result["implied_valuation_high"]) / 2
        else:
            entry_value = (company.get("last_round") or {}).get("valuation")

    if exit_multiple is None:
        exit_multiple = target_comp.get("ev_revenue")

    exit_revenue = target_comp.get("revenue_ttm")
    investment_amount = company.get("proposed_investment")

    scenarios = {}
    for key in ("baseline", "accelerated"):
        years = growth_result[key]["years_to_parity"]
        exit_value = exit_revenue * exit_multiple if (exit_revenue and exit_multiple) else None
        if entry_value and exit_value and years:
            r = compute_returns(entry_value, exit_value, years, investment_amount)
        else:
            r = {"moic": None, "irr": None, "exit_proceeds": None, "profit": None}
        r["years"] = years
        r["exit_value"] = exit_value
        # A triple-digit MOIC almost always means the underlying growth
        # trajectory (years-to-parity) is extrapolated from a starting
        # revenue far below anything in the comp panel -- see growth.py's
        # extrapolated_below_comp_data flag -- not a genuine return
        # forecast. Flag it here too so it survives even if a caller only
        # renders the returns output and not growth_result directly.
        if r.get("moic") and r["moic"] > 100:
            r["implausible"] = True
        scenarios[key] = r

    return {
        "entry_value": entry_value,
        "exit_multiple": exit_multiple,
        "exit_revenue": exit_revenue,
        "investment_amount": investment_amount,
        "scenarios": scenarios,
    }
