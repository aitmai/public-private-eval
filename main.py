"""CLI entrypoint.

    python main.py                  # print the default comp universe table
    python main.py --universe saas  # print a specific comp universe table
    python main.py example          # evaluate companies/example.yaml
"""
from __future__ import annotations

import argparse

import pandas as pd

from src.fetch import data_status, fetch_tickers, fetch_universe
from src.growth import DEFAULT_AI_ACCEL, project_both_scenarios
from src.match import resolve_target, suggest_comps
from src.metrics import enrich_universe
from src.valuation import evaluate, load_company

COMP_TABLE_COLUMNS = [
    "ticker",
    "sector",
    "revenue_growth",
    "profitability_margin",
    "ev_revenue",
    "rule_of_40",
]


def print_data_status(comps: list[dict]) -> None:
    """Warn about comps with missing or expired market data."""
    status = data_status(comps)
    if status["unavailable"]:
        print(f"WARNING: no market data available for {', '.join(status['unavailable'])}")
    if status["stale"]:
        print(f"WARNING: live refresh failed, using last saved data for {', '.join(status['stale'])}")


def print_comp_table(comps: list[dict]) -> None:
    print_data_status(comps)
    df = pd.DataFrame(comps)
    for col in COMP_TABLE_COLUMNS:
        if col not in df.columns:
            df[col] = None
    df = df[COMP_TABLE_COLUMNS].rename(columns={"revenue_growth": "growth", "profitability_margin": "margin"})
    with pd.option_context("display.float_format", "{:.2f}".format):
        print(df.to_string(index=False))


def print_valuation(company: dict, result: dict) -> None:
    print(f"\n=== {company.get('name', 'private company')} ===")
    print(f"ARR: ${company.get('arr', 0):,.0f}  growth: {company.get('revenue_growth', 0):.0%}  "
          f"FCF margin: {company.get('fcf_margin', 0):.0%}")

    fit = result["fit"]
    if fit.get("intercept") is None:
        print(f"Not enough comps with complete data to fit a regression ({fit['n']} usable, at least {fit['min_n']} needed).")
        return

    print(f"\nComp-set regression: EV/Revenue = {fit['intercept']:.1f} + {fit['growth_coef']:.1f}*growth "
          f"+ {fit['margin_coef']:.1f}*margin  (R^2={fit['r2']:.2f}, n={fit['n']})")

    if result["implied_multiple"] is not None:
        print(f"Implied EV/Revenue multiple: {result['implied_multiple']:.1f}x")
    if result["implied_valuation_low"] is not None:
        lo, hi = result["implied_valuation_low"], result["implied_valuation_high"]
        dlo, dhi = result["discount_band"]
        print(f"Implied valuation range (after {dlo:.0%}-{dhi:.0%} private-market discount): "
              f"${lo:,.0f} - ${hi:,.0f}")

    if result["rule_of_40"] is not None:
        print(f"Rule of 40: {result['rule_of_40']:.0f}")

    p = result["percentiles"]
    print(f"Percentile vs. comp set -- growth: {p['growth']}, margin: {p['margin']}, rule of 40: {p['rule_of_40']}")

    if result["last_round_flag"]:
        print(f"Last round: {result['last_round_flag']}")

    for w in result["warnings"]:
        print(f"WARNING: {w}")


def print_trajectory(company: dict, target_ticker: str, result: dict) -> None:
    print(f"\n=== Growth trajectory to {target_ticker}'s scale ===")
    fit = result["fit"]
    if fit.get("a") is None:
        print("Not enough data across the universe to fit a growth-decay curve.")
        return
    if fit.get("plausible") is False:
        print("WARNING: fitted curve shows growth *increasing* with revenue scale -- treat with suspicion, likely a small/noisy panel.")

    for label, key in [("Baseline", "baseline"), (f"AI-accelerated (+{result['ai_accel']:.0%})", "accelerated")]:
        r = result[key]
        years = r["years_to_parity"]
        years_str = f"{years} years" if years is not None else f"not reached within {years or '25'} years"
        print(f"{label}: {years_str} to reach {target_ticker}'s current revenue (${r['target_revenue']:,.0f})")

    if result["baseline"]["extrapolated_below_comp_data"]:
        print(f"WARNING: {company.get('name', 'this company')}'s starting revenue is below the lowest revenue "
              f"observed in the comp panel (${fit['min_revenue']:,.0f}) -- the curve is extrapolated downward, "
              f"not fit to data at this scale.")
    if result["baseline"]["extrapolated_above_comp_data"]:
        print(f"WARNING: {target_ticker}'s revenue is above the highest revenue observed in the comp panel "
              f"(${fit['max_revenue']:,.0f}) -- the curve is extrapolated upward.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("company", nargs="?", help="company name under companies/ (without .yaml)")
    parser.add_argument("--universe", default="saas", help="peer universe under comps/ (default: saas)")
    parser.add_argument("--suggest", action="store_true", help="print a ranked comp suggestion shortlist instead of evaluating")
    parser.add_argument("--trajectory", metavar="TICKER", help="project growth trajectory to this target comp's scale")
    parser.add_argument("--ai-accel", type=float, default=DEFAULT_AI_ACCEL, help=f"AI-accelerated growth boost (default {DEFAULT_AI_ACCEL:.0%})")
    args = parser.parse_args()

    if args.company is None:
        comps = enrich_universe(fetch_universe(args.universe))
        print_comp_table(comps)
        return

    company = load_company(args.company)

    if args.suggest:
        print_data_status(fetch_universe(args.universe))
        print(f"Suggested comps for {company.get('name', args.company)} (review before adding to comps:):\n")
        for r in suggest_comps(company, universe_name=args.universe):
            print(f"  {r['ticker']:6} score={r['score']:.2f}  {', '.join(r['reasons'])}")
        return

    if args.trajectory:
        # The decay curve needs a broad, well-populated panel to fit
        # reliably -- pulled from the full named universe, not the
        # company's own narrow comps: list (which might be 2-3 tickers).
        universe_comps = enrich_universe(fetch_universe(args.universe))
        target = resolve_target(company, universe_comps, args.trajectory)
        print_data_status(universe_comps)
        if target is None or not target.get("revenue_ttm"):
            print(f"'{args.trajectory}' not found in universe '{args.universe}' or the company's comps, or missing revenue data.")
            return
        growth = company.get("revenue_growth")
        revenue = company.get("arr")
        if growth is None or revenue is None:
            print("Company is missing arr/revenue_growth -- can't project a trajectory.")
            return
        result = project_both_scenarios(revenue, growth, target["revenue_ttm"], universe_comps, ai_accel=args.ai_accel)
        print_trajectory(company, target["ticker"], result)
        return

    tickers = company.get("comps") or []
    if tickers:
        comps = fetch_tickers(tickers)
    else:
        print(f"(no explicit comps set on {args.company} -- using the full '{args.universe}' universe; "
              f"run src/match.py to narrow this down)")
        comps = fetch_universe(args.universe)

    print_comp_table(enrich_universe(comps))
    result = evaluate(company, comps)
    print_valuation(company, result)


if __name__ == "__main__":
    main()
