"""Sales Pipeline & Funnel Model: stage-to-stage conversion rates, and the
revenue implied by funnel volume -- a cross-check against the company's
stated new-logo ARR, not a from-scratch forecast (pure private/internal
data; no public analog exists even for a public company).
"""
from __future__ import annotations


def analyze_funnel(company: dict) -> dict:
    stages = company.get("funnel")
    if not stages:
        return {"stages": [], "overall_conversion": None, "implied_new_arr": None, "stated_new_logo_arr": None, "missing": ["funnel"]}

    rows = []
    prev_count = None
    for stage in stages:
        count = stage.get("count")
        conversion = (count / prev_count) if (prev_count and count is not None) else None
        rows.append({"stage": stage.get("stage"), "count": count, "conversion_from_prior": conversion})
        prev_count = count

    closed_won = stages[-1].get("count") if stages else None
    avg_acv = company.get("avg_acv")
    implied_new_arr = closed_won * avg_acv if (closed_won and avg_acv) else None

    overall_conversion = None
    if stages and stages[0].get("count") and closed_won:
        overall_conversion = closed_won / stages[0]["count"]

    stated_new_logo_arr = (company.get("arr_bridge") or {}).get("new_logo_arr")

    return {
        "stages": rows,
        "overall_conversion": overall_conversion,
        "implied_new_arr": implied_new_arr,
        "stated_new_logo_arr": stated_new_logo_arr,
        "missing": [],
    }
