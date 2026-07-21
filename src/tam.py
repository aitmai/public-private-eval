"""TAM Model: bottom-up market sizing (target customers × ACV), compared
against the top-down figure the company supplied.

Top-down TAM (industry-report-based, e.g. Gartner/IDC sizing) has no free,
reliable public data source -- it stays a flat user-supplied number (`tam`
in the company YAML). This only adds the bottom-up half and a comparison.
"""
from __future__ import annotations


def bottom_up_tam(company: dict) -> dict:
    target_customers = company.get("target_customer_count")
    avg_acv = company.get("avg_acv")
    top_down_tam = company.get("tam")

    if target_customers is None or avg_acv is None:
        missing = [n for n, v in [("target_customer_count", target_customers), ("avg_acv", avg_acv)] if v is None]
        return {"bottom_up_tam": None, "top_down_tam": top_down_tam, "ratio_bottom_to_top": None, "current_penetration": None, "missing": missing}

    bottom_up = target_customers * avg_acv
    ratio = (bottom_up / top_down_tam) if top_down_tam else None

    penetration = None
    arr = company.get("arr")
    if arr and bottom_up:
        penetration = arr / bottom_up

    return {
        "bottom_up_tam": bottom_up,
        "top_down_tam": top_down_tam,
        "ratio_bottom_to_top": ratio,
        "current_penetration": penetration,
        "missing": [],
    }
