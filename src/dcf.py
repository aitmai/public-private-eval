"""DCF: present value of projected free cash flows + a terminal value.

No observable beta exists for a private company, so WACC is built up from
the comp set's average (levered) beta -- a real simplification (skips
unlevering/relevering for capital-structure differences between comps and
the target) stated here rather than hidden. Terminal value uses the same
multiple-based approach as returns.py (a target comp's EV/Revenue applied to
the projection's terminal revenue) rather than Gordon Growth, for
consistency with the rest of this tool and to avoid a second, harder-to-
defend terminal-growth-rate assumption.
"""
from __future__ import annotations

import yfinance as yf

from src.fetch import yahoo_in_cooldown
from src.growth import MIN_GROWTH_FLOOR, build_growth_decay_panel, curve_growth_at, fit_decay_curve

DEFAULT_RISK_FREE_RATE = 0.045      # illustrative fallback if the live ^TNX fetch fails
DEFAULT_EQUITY_RISK_PREMIUM = 0.05  # widely-cited long-run academic ballpark (e.g. Damodaran)
DEFAULT_ILLIQUIDITY_PREMIUM = 0.03  # private companies trade at a discount for illiquidity/risk
DEFAULT_TERMINAL_FCF_MARGIN = 0.20  # mature-SaaS FCF margin assumption
DEFAULT_YEARS = 5


def fetch_risk_free_rate(default: float = DEFAULT_RISK_FREE_RATE) -> float:
    """Live 10-year Treasury yield (^TNX) as a risk-free rate proxy. Falls
    back to an illustrative default only if the live fetch fails."""
    if yahoo_in_cooldown():
        return default
    try:
        info = yf.Ticker("^TNX").info
        price = info.get("regularMarketPrice") or info.get("previousClose")
        if price:
            return price / 100
    except Exception:
        pass
    return default


def build_wacc(
    comps: list[dict],
    risk_free_rate: float | None = None,
    equity_risk_premium: float = DEFAULT_EQUITY_RISK_PREMIUM,
    illiquidity_premium: float = DEFAULT_ILLIQUIDITY_PREMIUM,
) -> dict:
    betas = [c["beta"] for c in comps if c.get("beta") is not None]
    rfr = risk_free_rate if risk_free_rate is not None else fetch_risk_free_rate()

    if not betas:
        return {"wacc": None, "beta": None, "risk_free_rate": rfr, "missing": ["no comp has beta data -- refetch comps"]}

    avg_beta = sum(betas) / len(betas)
    cost_of_equity = rfr + avg_beta * equity_risk_premium
    wacc = cost_of_equity + illiquidity_premium

    return {
        "wacc": wacc,
        "beta": avg_beta,
        "beta_n": len(betas),
        "risk_free_rate": rfr,
        "equity_risk_premium": equity_risk_premium,
        "illiquidity_premium": illiquidity_premium,
        "cost_of_equity": cost_of_equity,
        "missing": [],
    }


def project_fcf(
    start_revenue: float,
    start_growth: float,
    fit: dict,
    years: int,
    current_fcf_margin: float,
    terminal_fcf_margin: float = DEFAULT_TERMINAL_FCF_MARGIN,
) -> list[dict]:
    """Revenue path reuses growth.py's decay-curve mechanics (same anchoring
    logic as the trajectory model, for consistency); FCF margin ramps
    linearly from current to a terminal assumption."""
    curve_growth_at_start = curve_growth_at(fit, start_revenue)
    offset = (start_growth - curve_growth_at_start) if curve_growth_at_start is not None else 0.0

    revenue = start_revenue
    growth = start_growth
    rows = []
    for year in range(1, years + 1):
        revenue = revenue * (1 + growth)
        curve_g = curve_growth_at(fit, revenue)
        growth = max((curve_g + offset), MIN_GROWTH_FLOOR) if curve_g is not None else max(growth, MIN_GROWTH_FLOOR)
        margin = current_fcf_margin + (terminal_fcf_margin - current_fcf_margin) * (year / years)
        fcf = revenue * margin
        rows.append({"year": year, "revenue": revenue, "fcf_margin": margin, "fcf": fcf})
    return rows


def run_dcf(
    company: dict,
    universe_comps: list[dict],
    exit_multiple: float,
    years: int = DEFAULT_YEARS,
    terminal_fcf_margin: float = DEFAULT_TERMINAL_FCF_MARGIN,
) -> dict:
    start_revenue = company.get("arr")
    start_growth = company.get("revenue_growth")
    current_fcf_margin = company.get("fcf_margin")
    missing = [
        name
        for name, val in [("arr", start_revenue), ("revenue_growth", start_growth), ("fcf_margin", current_fcf_margin)]
        if val is None
    ]
    if missing:
        return {"enterprise_value": None, "missing": missing}

    panel = build_growth_decay_panel(universe_comps)
    fit = fit_decay_curve(panel)
    if fit.get("a") is None:
        return {"enterprise_value": None, "missing": ["not enough comp data to fit a growth curve"]}

    wacc_info = build_wacc(universe_comps)
    wacc = wacc_info.get("wacc")
    if wacc is None:
        return {"enterprise_value": None, "wacc_info": wacc_info, "missing": wacc_info.get("missing", ["could not build WACC"])}

    fcf_rows = project_fcf(start_revenue, start_growth, fit, years, current_fcf_margin, terminal_fcf_margin)

    pv_fcf = sum(row["fcf"] / (1 + wacc) ** row["year"] for row in fcf_rows)
    terminal_revenue = fcf_rows[-1]["revenue"]
    terminal_value = terminal_revenue * exit_multiple
    pv_terminal = terminal_value / (1 + wacc) ** years
    enterprise_value = pv_fcf + pv_terminal

    return {
        "fcf_rows": fcf_rows,
        "wacc_info": wacc_info,
        "pv_fcf": pv_fcf,
        "terminal_revenue": terminal_revenue,
        "terminal_value": terminal_value,
        "pv_terminal": pv_terminal,
        "enterprise_value": enterprise_value,
        "years": years,
        "exit_multiple": exit_multiple,
        "missing": [],
    }
