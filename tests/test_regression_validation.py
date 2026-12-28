import unittest

import numpy as np

from src.metrics import fit_multiple_regression
from src.valuation import evaluate


def make_comp(growth, margin, multiple):
    """A fetched comp whose derived growth, margin and EV/Revenue are these."""
    return {
        "ticker": "TEST",
        "revenue_ttm": 1e9,
        "enterprise_value": multiple * 1e9,
        "revenue_growth": growth,
        "free_cashflow": margin * 1e9,
        "ev_revenue": multiple,
        "profitability_margin": margin,
    }


def make_comps(n, noise, seed=0):
    """Multiples of 5 + 20*growth + 10*margin, plus random noise."""
    rng = np.random.default_rng(seed)
    growth, margin = rng.uniform(0.1, 0.5, n), rng.uniform(0.05, 0.4, n)
    multiple = 5 + 20 * growth + 10 * margin + rng.normal(0, noise, n)
    return [make_comp(g, m, ev) for g, m, ev in zip(growth, margin, multiple)]


class TestLeaveOneOut(unittest.TestCase):
    def test_matches_refitting_without_each_comp(self):
        comps = make_comps(8, noise=3)
        x = np.array([[1, c["revenue_growth"], c["profitability_margin"]] for c in comps])
        y = np.array([c["ev_revenue"] for c in comps])
        errors = []
        for i in range(len(y)):
            keep = np.arange(len(y)) != i
            coefs = np.linalg.lstsq(x[keep], y[keep], rcond=None)[0]
            errors.append(y[i] - x[i] @ coefs)
        errors = np.array(errors)

        fit = fit_multiple_regression(comps)

        self.assertAlmostEqual(fit["cv_mae"], np.abs(errors).mean())
        self.assertAlmostEqual(fit["cv_r2"], 1 - (errors**2).sum() / ((y - y.mean()) ** 2).sum())

    def test_real_relationship_scores_high(self):
        self.assertGreater(fit_multiple_regression(make_comps(10, noise=0.1))["cv_r2"], 0.95)

    def test_noise_looks_better_in_sample_than_out_of_sample(self):
        rng = np.random.default_rng(1)
        fits = [
            fit_multiple_regression(
                [make_comp(g, m, ev) for g, m, ev in zip(rng.uniform(0.1, 0.5, 5), rng.uniform(0, 0.4, 5), rng.uniform(2, 30, 5))]
            )
            for _ in range(200)
        ]
        self.assertGreater(np.median([f["r2"] for f in fits]), 0.3)
        self.assertLess(np.median([f["cv_r2"] for f in fits]), 0)

    def test_undefined_when_one_comp_decides_its_own_fit(self):
        # Only one comp has a different margin, so without it there is no margin slope.
        comps = [make_comp(g, 0.2, 10 + g) for g in (0.1, 0.2, 0.3, 0.4)] + [make_comp(0.25, 0.4, 15)]
        fit = fit_multiple_regression(comps)
        self.assertIsNone(fit["cv_r2"])
        self.assertIsNone(fit["cv_mae"])

    def test_too_few_comps(self):
        self.assertIsNone(fit_multiple_regression(make_comps(4, noise=1))["cv_r2"])


class TestReliabilityWarning(unittest.TestCase):
    company = {"arr": 10e6, "revenue_growth": 0.3, "fcf_margin": 0.2}

    def has_warning(self, comps):
        return any("unseen comps poorly" in w for w in evaluate(self.company, comps)["warnings"])

    def test_warns_when_fit_does_not_generalise(self):
        self.assertTrue(self.has_warning(make_comps(6, noise=30)))

    def test_silent_when_fit_generalises(self):
        self.assertFalse(self.has_warning(make_comps(10, noise=0.1)))

    def test_silent_when_there_is_no_fit(self):
        self.assertFalse(self.has_warning(make_comps(3, noise=1)))


if __name__ == "__main__":
    unittest.main()
