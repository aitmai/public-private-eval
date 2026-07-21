"""Scenario & Sensitivity Analysis: how IRR/MOIC move as core assumptions --
growth rate, exit multiple -- are flexed. A grid built directly on top of
growth.py + returns.py rather than re-deriving anything.
"""
from __future__ import annotations

from src.growth import build_growth_decay_panel, fit_decay_curve, project_trajectory
from src.returns import compute_returns

DEFAULT_DELTAS = [-0.20, -0.10, 0.0, 0.10, 0.20]


def sensitivity_grid(
    company: dict,
    universe_comps: list[dict],
    target_comp: dict,
    entry_value: float,
    growth_deltas: list[float] = DEFAULT_DELTAS,
    multiple_deltas: list[float] = DEFAULT_DELTAS,
) -> dict:
    start_revenue = company.get("arr")
    base_growth = company.get("revenue_growth")
    base_multiple = target_comp.get("ev_revenue")
    target_revenue = target_comp.get("revenue_ttm")

    missing = [
        name
        for name, val in [
            ("arr", start_revenue),
            ("revenue_growth", base_growth),
            ("target comp ev_revenue", base_multiple),
            ("target comp revenue_ttm", target_revenue),
            ("entry_value", entry_value),
        ]
        if not val
    ]
    if missing:
        return {"grid": [], "missing": missing}

    panel = build_growth_decay_panel(universe_comps)
    fit = fit_decay_curve(panel)
    if fit.get("a") is None:
        return {"grid": [], "missing": ["not enough comp data to fit a growth curve"]}

    grid = []
    for gd in growth_deltas:
        growth = base_growth * (1 + gd)
        traj = project_trajectory(start_revenue, growth, target_revenue, fit, ai_accel=0.0)
        years = traj["years_to_parity"]
        row = []
        for md in multiple_deltas:
            multiple = base_multiple * (1 + md)
            exit_value = target_revenue * multiple
            r = compute_returns(entry_value, exit_value, years) if years else {"irr": None, "moic": None}
            row.append({"growth": growth, "multiple": multiple, "years": years, "irr": r.get("irr"), "moic": r.get("moic")})
        grid.append(row)

    return {"growth_deltas": growth_deltas, "multiple_deltas": multiple_deltas, "base_growth": base_growth, "base_multiple": base_multiple, "grid": grid, "missing": []}
