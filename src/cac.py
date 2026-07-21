"""CAC Efficiency & Payback Model: CAC, LTV, LTV:CAC, payback period, and a
simplified (annualized) Magic Number.

A company doesn't necessarily track "new customers acquired" as a clean
number the way it tracks ARR -- this approximates it as new_logo_arr /
avg_acv (average deal size), the same approximation Associates reach for
when a company can't produce an exact new-logo count. Stated explicitly so
it isn't mistaken for a company-reported figure.
"""
from __future__ import annotations

REQUIRED_FIELDS = ["sales_marketing_spend", "avg_acv", "gross_margin", "avg_churn_rate"]


def compute_cac_ltv(company: dict) -> dict:
    sm_spend = company.get("sales_marketing_spend")
    avg_acv = company.get("avg_acv")
    gross_margin = company.get("gross_margin")
    churn_rate = company.get("avg_churn_rate")
    arr_bridge = company.get("arr_bridge") or {}
    new_logo_arr = arr_bridge.get("new_logo_arr")
    expansion_arr = arr_bridge.get("expansion_arr")

    missing = [f for f in REQUIRED_FIELDS if company.get(f) is None]
    if new_logo_arr is None:
        missing.append("arr_bridge.new_logo_arr")
    if missing:
        return {"cac": None, "ltv": None, "ltv_cac_ratio": None, "payback_months": None, "magic_number": None, "missing": missing}

    new_customers_est = (new_logo_arr / avg_acv) if avg_acv else None
    cac = (sm_spend / new_customers_est) if new_customers_est else None
    ltv = (avg_acv * gross_margin) / churn_rate if churn_rate else None
    ltv_cac_ratio = (ltv / cac) if (ltv and cac) else None
    payback_months = (cac / (avg_acv * gross_margin / 12)) if (cac and avg_acv and gross_margin) else None
    # Simplified/annualized Magic Number: gross new ARR added (new logo +
    # expansion) per dollar of S&M spend over the same trailing-12-month
    # window. The textbook Bessemer formula uses one quarter's ARR delta
    # annualized against the *prior* quarter's S&M spend -- this trades that
    # precision for working off the same trailing-12mo ARR bridge as
    # everything else here, rather than requiring quarterly data we don't have.
    magic_number = ((new_logo_arr + (expansion_arr or 0)) / sm_spend) if sm_spend else None

    return {
        "new_customers_est": new_customers_est,
        "cac": cac,
        "ltv": ltv,
        "ltv_cac_ratio": ltv_cac_ratio,
        "payback_months": payback_months,
        "magic_number": magic_number,
        "missing": [],
    }


def benchmark_note(ltv_cac_ratio: float | None, payback_months: float | None) -> str | None:
    if ltv_cac_ratio is None:
        return None
    parts = []
    if ltv_cac_ratio >= 3:
        parts.append("LTV:CAC ≥ 3x is the traditional healthy-efficiency bar.")
    else:
        parts.append("LTV:CAC below 3x — acquisition efficiency is a real underwriting concern.")
    if payback_months is not None:
        if payback_months <= 18:
            parts.append("Payback under 18 months is generally considered efficient for enterprise SaaS.")
        else:
            parts.append("Payback over 18 months means capital is tied up a long time per customer.")
    return " ".join(parts)
