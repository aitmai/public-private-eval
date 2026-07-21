"""ARR Build Model: the New Logo / Expansion / Contraction / Churn bridge
from starting to ending ARR, plus a forward projection.
"""
from __future__ import annotations

REQUIRED_FIELDS = ["starting_arr", "new_logo_arr", "expansion_arr", "contraction_arr", "churn_arr"]


def arr_bridge_table(arr_bridge: dict) -> dict:
    """Bridge table rows: (label, delta, running total), for display as a
    waterfall. Same reconciliation math as cohort.compute_retention."""
    missing = [k for k in REQUIRED_FIELDS if arr_bridge.get(k) is None]
    if missing:
        return {"rows": [], "ending_arr": None, "missing": missing}

    starting = arr_bridge["starting_arr"]
    rows = [("Starting ARR", starting, starting)]
    running = starting
    for label, key in [
        ("+ New Logo ARR", "new_logo_arr"),
        ("+ Expansion ARR", "expansion_arr"),
        ("− Contraction ARR", "contraction_arr"),
        ("− Churn ARR", "churn_arr"),
    ]:
        running += arr_bridge[key]
        rows.append((label, arr_bridge[key], running))

    return {"rows": rows, "ending_arr": running, "missing": []}


def project_arr(arr_bridge: dict, periods: int = 3, decay: float = 0.0) -> list[dict]:
    """Roll the bridge forward `periods` years, holding each component's
    contribution rate (as a % of that period's starting ARR) constant,
    optionally shrinking it by `decay` per period. An explicit, visible
    projection assumption -- not a company-supplied forecast.
    """
    missing = [k for k in REQUIRED_FIELDS if arr_bridge.get(k) is None]
    if missing:
        return []

    starting = arr_bridge["starting_arr"]
    if not starting or starting <= 0:
        return []
    ending = starting + sum(arr_bridge[k] for k in ("new_logo_arr", "expansion_arr", "contraction_arr", "churn_arr"))

    rates = {k: arr_bridge[k] / starting for k in ("new_logo_arr", "expansion_arr", "contraction_arr", "churn_arr")}

    rows = []
    period_start = ending
    for period in range(1, periods + 1):
        fade = (1 - decay) ** period
        new_logo = period_start * rates["new_logo_arr"] * fade
        expansion = period_start * rates["expansion_arr"] * fade
        contraction = period_start * rates["contraction_arr"]
        churn = period_start * rates["churn_arr"]
        period_end = period_start + new_logo + expansion + contraction + churn
        rows.append(
            {
                "period": period,
                "starting_arr": period_start,
                "new_logo_arr": new_logo,
                "expansion_arr": expansion,
                "contraction_arr": contraction,
                "churn_arr": churn,
                "ending_arr": period_end,
            }
        )
        period_start = period_end

    return rows
