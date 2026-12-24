"""Behaviour of the tool when Yahoo Finance data is missing, stale or partial."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from src import fetch
from src.match import resolve_target
from src.metrics import MIN_REGRESSION_COMPS, enrich_universe
from src.valuation import evaluate, load_company

INFO = {"shortName": "Test Co", "totalRevenue": 1_000, "marketCap": 9_000, "enterpriseValue": 8_000}


class FakeTicker:
    """Stand-in for yfinance.Ticker with a fixed info payload."""

    quarterly_income_stmt = None
    financials = None

    def __init__(self, info):
        self.info = info


class MarketDataTestCase(unittest.TestCase):
    """Isolates the cache directory and Yahoo cooldown for each test."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        for name, value in (("CACHE_DIR", self.cache), ("_yahoo_down_until", 0.0)):
            patcher = patch.object(fetch, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(fetch.yf, "Ticker")
        self.ticker = patcher.start()
        self.addCleanup(patcher.stop)
        fetch.logger.disabled = True
        self.addCleanup(setattr, fetch.logger, "disabled", False)

    def write_cache(self, ticker, age_hours):
        """Store a cached record of the given age."""
        record = {"ticker": ticker, "revenue_ttm": 500, "fetched_at": time.time() - age_hours * 3600}
        (self.cache / f"{ticker}.json").write_text(json.dumps(record))


class FetchTests(MarketDataTestCase):
    def test_success_is_cached(self):
        self.ticker.return_value = FakeTicker(INFO)
        self.assertEqual(fetch.fetch_comp("AAA")["revenue_ttm"], 1_000)
        fetch.fetch_comp("AAA")
        self.assertEqual(self.ticker.call_count, 1)

    def test_expired_cache_is_used_when_yahoo_fails(self):
        self.write_cache("AAA", age_hours=72)
        self.ticker.side_effect = TimeoutError
        comp = fetch.fetch_comp("AAA")
        self.assertEqual(comp["revenue_ttm"], 500)
        self.assertTrue(comp["stale"])

    def test_outage_stops_further_requests_until_cooldown_ends(self):
        self.ticker.side_effect = TimeoutError
        comps = fetch.fetch_tickers(["AAA", "BBB", "CCC"])
        self.assertEqual(fetch.data_status(comps)["unavailable"], ["AAA", "BBB", "CCC"])
        self.assertEqual(self.ticker.call_count, 1)

        fetch._yahoo_down_until = time.time() - 1
        self.ticker.side_effect = None
        self.ticker.return_value = FakeTicker(INFO)
        self.assertNotIn("unavailable", fetch.fetch_comp("AAA"))

    def test_empty_response_is_not_cached_and_does_not_block_others(self):
        self.ticker.side_effect = lambda t: FakeTicker({} if t == "BAD" else INFO)
        bad, good = fetch.fetch_tickers(["BAD", "AAA"])
        self.assertTrue(bad["unavailable"])
        self.assertEqual(good["revenue_ttm"], 1_000)
        self.assertFalse((self.cache / "BAD.json").exists())


class TargetTests(MarketDataTestCase):
    def test_company_comp_outside_universe_is_a_valid_target(self):
        self.ticker.return_value = FakeTicker(INFO)
        target = resolve_target({"comps": ["OUT"]}, [{"ticker": "AAA"}], "out")
        self.assertEqual(target["ticker"], "OUT")
        self.assertEqual(target["ev_revenue"], 8)

    def test_unrelated_ticker_is_rejected(self):
        self.assertIsNone(resolve_target({"comps": ["OUT"]}, [{"ticker": "AAA"}], "ZZZ"))
        self.ticker.assert_not_called()


class ValuationTests(unittest.TestCase):
    def test_example_company_has_enough_comps(self):
        self.assertGreaterEqual(len(load_company("example")["comps"]), MIN_REGRESSION_COMPS)

    def test_no_valuation_when_all_comps_are_unavailable(self):
        comps = enrich_universe([{"ticker": t, "unavailable": True} for t in "ABCDEF"])
        result = evaluate({"arr": 1, "revenue_growth": 1.0, "fcf_margin": 0.1}, comps)
        self.assertIsNone(result["implied_multiple"])


if __name__ == "__main__":
    unittest.main()
