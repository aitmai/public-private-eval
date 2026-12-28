# public-private-eval

## What this is

A Python tool for evaluating and comparing **private (target) companies** against **public market comps**, targeted at enterprise software / SaaS / AI / cybersecurity / cloud — the sectors a growth-stage investment firm invests in. It mirrors the core analytical workflow of a growth-equity Associate: build a comp set, benchmark a private company's metrics against it, and produce a valuation range + scorecard that could support sourcing/screening and IC memo prep.

Not a trading tool, not a portfolio tracker. Single purpose: given a private company's reported metrics, tell you where it stands relative to public peers and what that implies about valuation.

## Methodology reference

The core idea: public comps are disclosed and price-verified, private companies are not. So instead of taking a private company's self-reported numbers at face value, use public-market data and patterns to benchmark and score it — project where it would sit in a public comp set if it were public, and let that imply a valuation range.

Practically, that means:
- Public comps are the ground truth / calibration set (real revenue, real margins, real market-assigned multiples).
- The private company is scored by projecting where it would sit in that comp set if it were public.
- Emphasis on growth-adjusted multiples (not raw EV/Revenue) and Rule of 40, since those are the metrics that actually explain multiple dispersion in SaaS/cloud/AI comps.

## Design strategy

### 1. Data layer — public comps
- Pull financials for a configurable peer universe (ticker list) via `yfinance` (no paid API needed for MVP): current revenue, `revenueGrowth` (YoY), gross/operating margin, free cash flow, EV, market cap, cash/debt.
- Also pull each comp's available annual revenue history (`yfinance`'s free tier caps this at ~4 periods, and quarterly at ~5) — used by the growth-trajectory projection (§5), pooled *across every comp in the universe* rather than per-company (see §5 for why).
- Cache pulls locally (JSON under `data/cache/`, one file per ticker, time-boxed freshness) — avoid hammering the API on every run.
- Compute derived fields per comp: EV/Revenue, FCF margin (falls back to operating margin if FCF is unavailable), Rule of 40, EV/Revenue vs. growth+margin regression (this is the key relationship — multiple as a function of growth and profitability, not a flat peer-average multiple). Also flag when a private company's growth/margin falls outside the range any comp actually showed, so an implied multiple can be labeled "extrapolated" rather than presented as solid.

### 2. Private company input
- Structured input file per target company (`companies/<name>.yaml`): ARR/revenue, revenue growth rate, gross margin, burn/FCF margin, last round valuation + date, TAM estimate, sector/peer-group tag, business-model tag (subscription / usage-based / transaction), an explicit `comps:` list of tickers (can start empty), and a few qualitative fields (competitive moat notes, management notes) that stay qualitative — don't force a fake numeric score on things that are genuinely subjective.
- No scraping/inference of private financials — private data is always user-supplied, since it isn't public and shouldn't be guessed.

### 3. Private-to-public matching
Which public companies are the "right" comps is itself a judgment call — the same private company could reasonably be benchmarked against different peer sets depending on what you're trying to show, so this stays advisory, not automatic. Two modes:
- **Explicit (primary path)**: the `comps:` list in the company YAML names specific tickers directly. This is what the comparison engine actually uses — same as how an Associate would build a comp set by hand.
- **Suggested (helper)**: `src/match.py` proposes a ranked shortlist of candidate tickers from the configured peer universe (`comps/*.yaml`) for the user to review and copy into `comps:` — it never feeds the valuation engine directly. Ranking signals, cheapest/most reliable first:
  1. Sector/vertical tag match (hard filter) — from the peer-universe files' own tagging.
  2. Business-model tag match (subscription vs. usage-based vs. transaction) as a boost.
  3. Revenue-scale proximity (log-distance) — don't match a $5M ARR startup to a $2B-revenue public company just because they're in the same sector.
  4. Growth-rate proximity as a tiebreaker (similar growth stage tends to trade at similar multiples).
  5. (v2, optional) business-description text similarity via TF-IDF cosine similarity on `yfinance`'s `longBusinessSummary` — lightweight, no embeddings API, no paid service.
- Every suggestion shows *why* it was ranked (which signals matched), same principle as the valuation output: nothing black-box, everything auditable and overridable.
- **Third mode: manual browse/search over the full S&P 500** (`src/sp500.py`), for when the curated peer universe (`comps/*.yaml`, ~10 tickers) doesn't have the right candidate at all. Constituent list (ticker, name, GICS sector, sub-industry) is scraped from Wikipedia's maintained page (public reference data, cached locally for a week — see `data/cache/sp500.json`) and is metadata-only, no financials, so browsing/searching/filtering by sector is instant with no per-ticker API calls. Selecting a result still only adds a ticker to `comps:`, same review-and-add principle as the ranked suggestions — full financials for that ticker are fetched on demand the first time it's actually used in a comparison. Available both as its own browse page and inline on the company detail page scoped to `comps/add` for that company.

### 4. Comparison engine
- Use the private company's `comps:` list as the comp set (populated manually, via the matching helper, or via S&P 500 search above).
- Fit growth-adjusted multiple (EV/Revenue ~ f(growth rate, margin)) on the public comp set. This has 3 free parameters (intercept, growth, margin), so it requires **at least 5 comps** with complete data, not just 3 — at exactly 3 the system is exactly-determined and R²=1.00 by construction regardless of fit quality, which would be a misleading number to show as if it meant something.
- Report leave-one-out R² next to in-sample R², and warn when it is low. In-sample R² is scored on the comps the line was fit to, so on a small comp set it overstates how well the fit will do on a company it hasn't seen.
- Apply that fit to the private company's growth/margin profile → implied EV/Revenue multiple → implied valuation range (apply a private-market discount band, configurable, e.g. 20-40%, since private multiples trade below public for liquidity/risk reasons — make this assumption explicit and visible in output, not buried).
- Rule of 40 score and percentile-rank the private company against the comp set on growth, margin, and Rule of 40.
- Flag last-round valuation vs. implied valuation (over/under-valued relative to public benchmarks) if last round data is provided.

### 5. Growth trajectory & time-to-scale projection
Beyond "where does this private company sit today," project forward: how long would it plausibly take to reach a given public comp's current size, and does that change under an AI-accelerated growth assumption?

**Built differently than originally planned.** The original idea was to fit each comp's own growth-decay curve from its historical quarterly revenue (small-to-large journey). In practice, `yfinance`'s free tier only exposes ~5 quarters / ~4 annual periods per ticker — nowhere near enough history, and most public comps were already large by the time that window starts. Instead, `src/growth.py` pools `(revenue, growth-rate)` observations *across every comp in the universe* — each comp's current point plus one point per YoY step in its available annual history — into a single cross-sectional panel, and fits `growth ≈ a + b·log10(revenue)` on that (b expected negative: growth decays as revenue scales). More comps and more years in the peer universe directly improve this fit; a 2-3 ticker `comps:` list is too small to fit reliably, so the panel is built from the full named peer universe (`comps/*.yaml`), not the private company's own narrow `comps:` list.

- **Baseline path**: anchor the curve to the private company's *actual* current growth rate at its current revenue (not the curve's raw predicted value, which could jump the growth rate on day one) — carry the gap between actual and curve-predicted growth forward as a constant offset, so the company's own momentum decays at the panel's empirical rate. Compound forward year-by-year (capped at 25 years, growth floored at 2%) until projected revenue reaches the target comp's current revenue; report years-to-parity.
- **AI-accelerated path**: a second, explicitly separate scenario that boosts growth at every revenue level by a user-set percentage (default 30%). This number is **not derived by the tool** — there's no reliable dataset here, and fabricating one would violate the no-fabrication rule in Conventions. Always shown side-by-side with baseline, never blended into one number.
- **Extrapolation is flagged, not hidden, in both directions**: below the panel's observed revenue range (private companies routinely start well under the smallest revenue any public comp shows — usually the more severe risk) and above it (if the target comp is larger than anything in the panel). A visibly-implausible fit (growth *increasing* with revenue) is flagged too.
- **Chart display**: the underlying projection runs the full horizon for programmatic use, but the chart only plots up to a couple of years past whichever scenario reaches parity first — plotting the full 25 years lets a gently-decaying curve compound to absurd figures decades out and wrecks the axis scale.
- Output: a chart of projected revenue path(s) — baseline and AI-accelerated — against the target comp's current revenue as a milestone line, plus "X years (baseline) / Y years (AI-accelerated) to reach [comp]'s current scale." Feeds into the company detail page and memo, alongside the valuation output.

### 6. Web app — FastAPI + Jinja2/htmx
Server-rendered, not a SPA: FastAPI returns HTML directly. htmx handles interactivity (submitting a company form, refreshing comps, re-running valuation) by swapping HTML partials in place — no separate JS build step, no npm toolchain. CSS/htmx pulled from CDN `<script>`/`<link>` tags, not bundled.

Pages/routes:
- `GET /` — dashboard: list of saved companies, add-new form.
- `GET/POST /companies/{name}` — company detail: metrics form (ARR, growth, margin, TAM, last round, qualitative notes, comps) + on submit, htmx-swaps in the comp table, regression chart, scorecard, and implied valuation for that company.
- `GET /companies/{name}/suggest-comps` — htmx partial: ranked shortlist of candidate tickers from `match.py` with score breakdown and an "add" button per row that appends to the `comps:` field — review-and-accept, not auto-applied.
- `GET /public-companies` — standalone S&P 500 browse page: search box + sector dropdown, htmx-filtered table (`GET /public-companies/table`).
- `GET /companies/{name}/sp500-search?q=&sector=` — the same S&P 500 search scoped to one company, with an "Add" button per row that maps a ticker into that company's `comps:`. Requires a query or sector before showing results (defaulting to all 503 rows made this section ~5000px tall and buried everything below it — a real bug hit during build, not a hypothetical).
- `GET /companies/{name}/trajectory?target={ticker}&ai_accel={pct}` — htmx partial: growth-trajectory chart + years-to-parity figures (baseline and AI-accelerated) for a chosen target comp, with the acceleration % as a user-adjustable slider/field.
- `GET /compare?companies={slug}&companies={slug}&tickers={csv}` — side-by-side comparison (`src/compare.py`): mix private companies and public tickers as spreadsheet columns against a common metric set (revenue, growth, margins, multiple, Rule of 40, NRR/GRR where available, valuation/market cap), plus a calendar-quarter-bucketed revenue table for whichever selected entities are public tickers (private companies are a single current snapshot — no history to break out by quarter). Reachable from the nav or via checkboxes + "Compare selected" on the dashboard.
- `GET /companies/{name}/memo` — full IC-style memo view (same content as the detail page, laid out for printing/export).
- `GET /companies/{name}/memo.pdf` — optional PDF export of the memo (v2, only if actually needed — HTML memo is the real deliverable).

Charts render server-side as PNG/SVG (`matplotlib`, `Agg` backend) and get embedded as `<img>` — avoids pulling in a JS charting library.

### 7. Data & persistence — a real constraint, not an afterthought
Render Web Services have **ephemeral disk**: anything written to the filesystem (cached comp pulls, company YAML files created via the UI) is wiped on every redeploy and restart. That's fine for `data/cache/` (comps just re-fetch from `yfinance`), but **not fine for company data entered through the UI** — that would silently vanish.
- MVP: company definitions still live as YAML in `companies/`, committed to the repo — matches local CLI use and keeps the UI's "add company" form as a convenience over hand-editing a file, not the system of record.
- If/when companies need to be created and persisted purely through the browser (no git round-trip), swap in Render's free-tier Postgres instead of files — don't build that until it's actually needed.

### 8. Proposed layout
```
public-private-eval/
  data/cache/            # cached public comp pulls (ephemeral on Render — refetchable)
  companies/             # one YAML per private target company (source of truth, committed)
  comps/                 # peer-universe definitions (ticker lists by sector, with vertical/business-model tags)
  src/
    fetch.py             # yfinance pulls + caching
    metrics.py           # growth, margins, Rule of 40, multiple regression
    match.py             # private-to-public comp suggestion/ranking
    sp500.py             # S&P 500 constituent list (name/ticker/sector) -- fetch, cache, search
    valuation.py         # implied multiple/valuation for a private company
    growth.py            # pooled cross-sectional growth-decay curve + baseline/AI-accelerated trajectory projection
    charts.py            # matplotlib chart generation (PNG/SVG bytes)
  app/
    main.py              # FastAPI app + routes
    templates/           # Jinja2 templates (base layout, dashboard, company detail, S&P 500 browse, memo)
  main.py                # CLI entrypoint, still usable standalone: python main.py <company.yaml>
  requirements.txt
  render.yaml            # Render Blueprint (web service definition)
  runtime.txt            # pins the Python version Render builds with
```

### 9. Deployment — Render.com
- Single Web Service, `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- `render.yaml` blueprint checked into the repo so the service is reproducible from a fresh Render account (`env: python`, build command `pip install -r requirements.txt`) — deploy via Render's **New → Blueprint** flow, point it at the GitHub repo, it picks up `render.yaml` automatically.
- `runtime.txt` (`python-3.12.10`) pins Render's build to the same Python version used locally.
- No Node/build step — CDN-hosted htmx + CSS means static assets need no bundling.
- Free-tier caveats worth knowing going in: the service spins down when idle (cold start on the next request), and disk is ephemeral — `data/cache/` and any company YAML created *through the web UI* (not committed to the repo) are wiped on redeploy/restart.

### 10. Build order (MVP → v2)
1. Fetch + cache public comps (including quarterly revenue history), compute derived metrics, dump a comp table (CLI only) — verify the numbers look right before anything touches a browser.
2. Manual `comps:` list + growth-adjusted multiple regression + implied valuation for one hand-entered private company (still CLI).
3. Rule of 40 scorecard + percentile ranking.
4. `match.py` suggestion/ranking (sector, business model, revenue-scale, growth proximity) — still CLI, print the ranked shortlist.
5. `growth.py` baseline trajectory: fit the universe's pooled growth-decay curve, project the private company forward to a chosen target's scale, print years-to-parity (still CLI).
6. Add the AI-accelerated scenario alongside baseline (user-set acceleration parameter, shown side-by-side).
7. Wrap the above in FastAPI: dashboard + company detail page, server-rendered charts, htmx-driven form submit, suggest-comps and trajectory partials.
8. Memo view (printable HTML).
9. Deploy to Render (`render.yaml`, confirm cold-start + ephemeral disk behavior in practice).
10. (v2, only if useful) business-description text-similarity matching, multiple peer universes per sector, historical comp-set trend, PDF export, Postgres-backed company storage.

### 11. Additional financial models (Associate toolkit)
Beyond Trading Comps (§4) and Growth Trajectory (§5), the app has a `/companies/{name}/models` hub linking to worksheet-style pages (spreadsheet-styled tables, `.sheet` CSS class in `base.html`) covering the rest of a growth-equity Associate's core toolkit. Same rules apply throughout: missing inputs are flagged (`missing` lists → red text), nothing is silently estimated, and every assumption that isn't derived from data is a visible, overridable parameter.

| Model | Module | Route | Key scope note |
|---|---|---|---|
| Cohort Retention (NRR/GRR) | `src/cohort.py` | `/models/retention` | Blended NRR/GRR from the `arr_bridge` YAML field, not per-cohort data — same granularity public SaaS companies voluntarily disclose. |
| CAC Efficiency & Payback | `src/cac.py` | `/models/cac` | New-customer count approximated as `new_logo_arr ÷ avg_acv` — stated explicitly, not presented as a company-reported headcount. |
| ARR Build | `src/arr_build.py` | `/models/arr-build` | Bridge table + a forward projection that holds each component's % of starting ARR flat (optionally decaying) — an explicit assumption, editable via query params. |
| Growth Equity IRR/MOIC | `src/returns.py` | `/models/returns` | Chains valuation.py's entry price + growth.py's hold period/exit scale — no new data pipeline. No leverage modeled. Flags `implausible` when MOIC > 100x (almost always means the growth trajectory is over-extrapolated, not a real return). |
| Discounted Cash Flow | `src/dcf.py` | `/models/dcf` | WACC built from the comp set's average *levered* beta (no unlevering/relevering — a real simplification) plus a live 10Y Treasury yield (`^TNX` via `yfinance`) as risk-free rate. Terminal value uses the target comp's current multiple, not Gordon Growth. |
| Forward P&L ("Three-Statement", scoped down) | `src/forecast.py` | `/models/forecast` | **Not a full three-statement model** — no balance sheet/capex/debt schedule exists in the private-company schema, and fabricating one would violate the no-fabrication rule. Simplified Revenue → Gross Profit → FCF only. Also shows a public-comp income-statement snapshot from data already fetched. |
| Precedent Transactions | `src/precedent.py` | `/models/precedent` | Reads `comps/precedent_deals.yaml`, shipped **empty** — no free API for historical M&A terms exists, and inventing deal figures from memory was explicitly rejected during build as a fabrication risk. Populate by hand from disclosed deal terms. |
| Scenario & Sensitivity | `src/sensitivity.py` | `/models/sensitivity` | IRR grid flexing growth rate and exit multiple ±20% (5×5), built directly on `growth.py` + `returns.py`. |
| TAM (bottom-up) | `src/tam.py` | `/models/tam` | Bottom-up only (`target_customer_count × avg_acv`) — top-down TAM has no free public data source, so it stays the flat `tam` field the company supplies; this just compares the two. |
| Sales Pipeline & Funnel | `src/funnel.py` | `/models/funnel` | Pure private/internal data (`funnel:` stage counts) — no public analog exists at all. Cross-checks funnel-implied new ARR against the stated ARR bridge rather than forecasting from scratch. |

New optional company YAML fields feeding these (see `companies/example.yaml`): `arr_bridge` (starting/new_logo/expansion/contraction/churn ARR), `sales_marketing_spend`, `customer_count`, `avg_churn_rate`, `target_customer_count`, `avg_acv`, `funnel` (list of `{stage, count}`), `proposed_investment`. All optional — each worksheet flags exactly what's missing rather than guessing.

## Conventions
- Python 3.11+, stdlib + `pandas`, `yfinance`, `matplotlib`, `fastapi`, `jinja2`, `uvicorn`, `lxml` (for `pandas.read_html`), `requests`. Frontend is server-rendered HTML + htmx via CDN — no npm/node toolchain, no JS framework.
- Dev server: `uvicorn app.main:app --reload` — scope `--reload-dir` to `app` and `src` (see `.claude/launch.json`), not the whole project root. Watching `.venv` too causes a multi-minute reload storm every time a dependency is installed. Even scoped, `--reload` has missed rapid batches of edits at least once during build — if routes/behavior don't match what you just wrote, do a clean stop/start before assuming there's a code bug.
- Never name a dict key `values` (or other `dict` method names) when it'll be accessed via Jinja dot-notation in a template — `row.values` resolves to the dict's built-in `.values()` bound method, not a `"values"` key, and fails with a confusing `Undefined.__format__` error only when the template tries to format it. Hit this for real in `compare.py`'s quarterly table; the key is called `by_ticker` instead.
- No fabricated financials, ever — public data comes from `yfinance`; private data comes only from the user-supplied YAML. If a field is missing, leave it blank/flagged in output rather than estimating it silently.
- Discount rates, comp universes, and regression assumptions are config, not hardcoded — they're judgment calls the user should be able to see and change.
