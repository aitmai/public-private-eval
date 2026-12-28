import math
import unittest

from src.growth import project_trajectory
from src.returns import compute_returns
from src.sensitivity import sensitivity_grid

# A flat curve keeps growth constant, so the exact answer is known.
FLAT_CURVE = {"a": 0.5, "b": 0.0, "min_revenue": 1.0, "max_revenue": 1e12}


def years_to(target, start=100.0, growth=0.5, **kwargs):
    return project_trajectory(start, growth, target, FLAT_CURVE, **kwargs)["years_to_parity"]


class TestYearsToParity(unittest.TestCase):
    def test_matches_compound_growth_formula(self):
        for target in (110, 149, 151, 300, 1000):
            with self.subTest(target=target):
                self.assertAlmostEqual(years_to(target), math.log(target / 100) / math.log(1.5))

    def test_whole_year_crossing_is_unchanged(self):
        self.assertAlmostEqual(years_to(225), 2.0)

    def test_small_change_in_target_gives_small_change_in_years(self):
        # Just below and just above the revenue reached at the end of year 2.
        self.assertAlmostEqual(years_to(224.9), years_to(225.1), places=2)

    def test_falls_inside_the_crossing_year_when_growth_decays(self):
        curve = {**FLAT_CURVE, "a": 1.0, "b": -0.2}
        result = project_trajectory(100.0, 0.6, 1000.0, curve)
        years = result["years_to_parity"]
        revenue = {year: value for year, value, _ in result["path"]}
        self.assertLess(revenue[math.floor(years)], 1000.0)
        self.assertGreaterEqual(revenue[math.ceil(years)], 1000.0)

    def test_already_at_target(self):
        self.assertEqual(years_to(100), 0.0)
        self.assertEqual(years_to(50), 0.0)

    def test_target_not_reached(self):
        self.assertIsNone(years_to(1e9, max_years=3))


class TestReturns(unittest.TestCase):
    def test_irr_equals_growth_when_the_multiple_is_constant(self):
        # Bought and sold at the same multiple, value grows exactly as fast as
        # revenue, so IRR must be the 50% growth rate whatever the target.
        for target in (160, 200, 400):
            with self.subTest(target=target):
                self.assertAlmostEqual(compute_returns(100, target, years_to(target))["irr"], 0.5)

    def test_faster_growth_never_leaves_irr_unchanged(self):
        # With whole years, neighbouring growth rates shared a hold period
        # and so showed identical IRRs.
        comps = [
            {"revenue_ttm": revenue, "revenue_growth": growth}
            for revenue, growth in ((1e9, 0.5), (2e9, 0.4), (4e9, 0.3), (8e9, 0.2))
        ]
        target = {"ev_revenue": 10.0, "revenue_ttm": 2e9}
        result = sensitivity_grid({"arr": 5e7, "revenue_growth": 1.0}, comps, target, entry_value=5e8)
        irrs = [row[2]["irr"] for row in result["grid"]]
        self.assertEqual(irrs, sorted(set(irrs)))


if __name__ == "__main__":
    unittest.main()
