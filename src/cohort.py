"""Cohort Retention Model: NRR and GRR from a trailing-12-month ARR bridge.

No cohort-level billing data is available for a private company through this
tool -- this produces blended (not per-cohort) NRR/GRR from the ARR bridge
the company supplies, which is the same level of detail public SaaS
companies voluntarily disclose in investor materials (a single NRR%, not a
full cohort table -- see CLAUDE.md).
"""
from __future__ import annotations

REQUIRED_FIELDS = ["starting_arr", "expansion_arr", "contraction_arr", "churn_arr"]


def compute_retention(arr_bridge: dict) -> dict:
    """arr_bridge: starting_arr, new_logo_arr (excluded from NRR/GRR by
    definition -- they measure the existing base, not new business),
    expansion_arr, contraction_arr (negative), churn_arr (negative).
    """
    missing = [k for k in REQUIRED_FIELDS if arr_bridge.get(k) is None]
    if missing:
        return {"nrr": None, "grr": None, "ending_arr": None, "missing": missing}

    starting = arr_bridge["starting_arr"]
    expansion = arr_bridge["expansion_arr"]
    contraction = arr_bridge["contraction_arr"]
    churn = arr_bridge["churn_arr"]
    new_logo = arr_bridge.get("new_logo_arr") or 0

    if not starting or starting <= 0:
        return {"nrr": None, "grr": None, "ending_arr": None, "missing": ["starting_arr must be > 0"]}

    nrr = (starting + expansion + contraction + churn) / starting
    grr = (starting + contraction + churn) / starting
    ending_arr = starting + new_logo + expansion + contraction + churn

    return {
        "nrr": nrr,
        "grr": grr,
        "ending_arr": ending_arr,
        "starting_arr": starting,
        "new_logo_arr": new_logo,
        "expansion_arr": expansion,
        "contraction_arr": contraction,
        "churn_arr": churn,
        "missing": [],
    }


def benchmark_note(nrr: float | None) -> str | None:
    """Widely-cited SaaS industry benchmark bands -- not derived from this
    tool's own comp data (no public company discloses per-competitor NRR in
    a structured, scrapeable way). Labeled as an external rule of thumb."""
    if nrr is None:
        return None
    if nrr >= 1.20:
        return "Best-in-class (≥120%) — top-decile enterprise SaaS territory."
    if nrr >= 1.10:
        return "Strong (110–120%) — healthy expansion-led growth."
    if nrr >= 1.00:
        return "Stable (100–110%) — retaining but not meaningfully expanding."
    return "Below 100% — net contraction; growth depends entirely on new logos."
