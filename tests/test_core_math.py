import pytest

from src.growth import (
    build_growth_decay_panel,
    fit_decay_curve,
    project_trajectory,
)
from src.metrics import (
    apply_regression,
    enrich_comp,
    fit_multiple_regression,
    in_observed_range,
    percentile_rank,
)


def test_enrich_comp_prefers_fcf_and_falls_back_to_op_margin():
    with_fcf = enrich_comp({
        "revenue_ttm": 100,
        "enterprise_value": 1000,
        "free_cashflow": 20,
        "revenue_growth": 0.30,
        "operating_margin": 0.10,
    })
    assert with_fcf["ev_revenue"] == 10.0
    assert with_fcf["fcf_margin"] == 0.20
    assert with_fcf["profitability_margin"] == 0.20
    assert with_fcf["rule_of_40"] == pytest.approx(50.0)

    fallback = enrich_comp({
        "revenue_ttm": 100,
        "enterprise_value": 800,
        "free_cashflow": None,
        "revenue_growth": 0.25,
        "operating_margin": 0.15,
    })
    assert fallback["fcf_margin"] is None
    assert fallback["profitability_margin"] == 0.15
    assert fallback["rule_of_40"] == pytest.approx(40.0)


def test_fit_multiple_regression_requires_five_comps():
    four_comps = [
        {"ev_revenue": 5 + i, "revenue_growth": 0.1 * (i + 1), "profitability_margin": 0.05 * i}
        for i in range(4)
    ]
    fit = fit_multiple_regression(four_comps)
    assert fit["intercept"] is None
    assert fit["r2"] is None
    assert fit["n"] == 4


def test_fit_and_apply_regression_linear():
    # EV/Rev = 2 + 10*growth + 5*margin
    comps = [
        {"ev_revenue": 2 + 10 * g + 5 * m, "revenue_growth": g, "profitability_margin": m}
        for g, m in [(0.1, 0.0), (0.2, 0.1), (0.3, 0.05), (0.4, 0.2), (0.5, 0.15)]
    ]
    fit = fit_multiple_regression(comps)
    assert fit["n"] == 5
    assert fit["r2"] == pytest.approx(1.0)
    assert apply_regression(fit, 0.25, 0.10) == pytest.approx(5.0)


def test_in_observed_range_and_percentile_rank():
    comps = [{"revenue_growth": g} for g in (0.10, 0.20, 0.30, 0.40)]
    assert in_observed_range(comps, "revenue_growth", 0.25) is True
    assert in_observed_range(comps, "revenue_growth", 0.50) is False
    assert percentile_rank(comps, "revenue_growth", 0.20) == pytest.approx(50.0)


def test_growth_panel_skips_non_positive_revenue():
    comps = [
        {
            "revenue_ttm": 100.0,
            "revenue_growth": 0.20,
            "annual_revenue": {2022: 50.0, 2023: 0.0, 2024: 80.0},
        }
    ]
    panel = build_growth_decay_panel(comps)
    assert all(r > 0 for r, _ in panel)


def test_fit_decay_curve_ignores_non_positive_panel_entries():
    panel = [(0.0, 0.5), (-10.0, 0.2), (100.0, 0.4), (500.0, 0.3), (1000.0, 0.2), (5000.0, 0.1)]
    fit = fit_decay_curve(panel)
    assert fit["n"] == 4
    assert fit["plausible"] is True


def test_project_trajectory_flags_extrapolation_and_parity():
    fit = {"a": 1.0, "b": -0.2, "min_revenue": 100.0, "max_revenue": 500.0, "n": 6, "plausible": True}
    res = project_trajectory(start_revenue=50.0, start_growth=0.50, target_revenue=1000.0, fit=fit)
    assert res["extrapolated_below_comp_data"] is True
    assert res["extrapolated_above_comp_data"] is True
    assert res["years_to_parity"] is not None

    with pytest.raises(ValueError):
        project_trajectory(start_revenue=0.0, start_growth=0.50, target_revenue=1000.0, fit=fit)
