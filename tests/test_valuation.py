import unittest
from unittest.mock import patch

from src.valuation import evaluate

# (revenue growth, FCF margin, EV/Revenue multiple) for five made-up comps
COMP_DATA = [(0.15, 0.10, 4), (0.20, 0.15, 6), (0.25, 0.20, 8), (0.30, 0.22, 11), (0.40, 0.25, 15)]
COMPS = [
    {"revenue_ttm": 100, "enterprise_value": multiple * 100, "free_cashflow": margin * 100, "revenue_growth": growth}
    for growth, margin, multiple in COMP_DATA
]


def private_company(growth, margin):
    return {"arr": 10_000_000, "revenue_growth": growth, "fcf_margin": margin, "last_round": {"valuation": 50_000_000}}


class ImpliedMultipleTests(unittest.TestCase):
    def assert_no_valuation(self, result):
        self.assertIsNone(result["implied_multiple"])
        self.assertIsNone(result["implied_valuation_low"])
        self.assertIsNone(result["implied_valuation_high"])
        self.assertIsNone(result["last_round_flag"])
        self.assertTrue(any("non-positive" in w for w in result["warnings"]))

    def test_negative_multiple_gives_no_valuation(self):
        self.assert_no_valuation(evaluate(private_company(0.02, -0.30), COMPS))

    def test_zero_multiple_gives_no_valuation(self):
        with patch("src.valuation.apply_regression", return_value=0.0):
            self.assert_no_valuation(evaluate(private_company(0.25, 0.20), COMPS))

    def test_positive_multiple_still_gives_valuation(self):
        result = evaluate(private_company(0.25, 0.20), COMPS)

        self.assertGreater(result["implied_multiple"], 0)
        self.assertLess(result["implied_valuation_low"], result["implied_valuation_high"])
        self.assertIsNotNone(result["last_round_flag"])
        self.assertFalse(any("non-positive" in w for w in result["warnings"]))
    def test_out_of_range_margin_keeps_positive_valuation(self):
        result = evaluate(private_company(0.25, 0.40), COMPS)

        self.assertGreater(result["implied_multiple"], 0)
        self.assertIsNotNone(result["implied_valuation_low"])
if __name__ == "__main__":
    unittest.main()
