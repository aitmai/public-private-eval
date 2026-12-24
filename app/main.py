"""FastAPI app: server-rendered HTML + htmx, no separate frontend build.
See CLAUDE.md section 6 for the route list and rationale."""
from pathlib import Path

import yaml
from fastapi import FastAPI, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from src.arr_build import arr_bridge_table, project_arr
from src.cac import compute_cac_ltv
from src.cac import benchmark_note as cac_benchmark_note
from src.charts import regression_chart, trajectory_chart
from src.cohort import compute_retention
from src.cohort import benchmark_note as nrr_benchmark_note
from src.compare import private_snapshot, public_snapshot, quarterly_table
from src.dcf import DEFAULT_TERMINAL_FCF_MARGIN, DEFAULT_YEARS, run_dcf
from src.fetch import data_status, fetch_tickers, fetch_universe
from src.forecast import private_forward_pl, public_comp_snapshot
from src.funnel import analyze_funnel
from src.growth import DEFAULT_AI_ACCEL, project_both_scenarios
from src.match import resolve_target, suggest_comps
from src.metrics import enrich_universe
from src.precedent import analyze as precedent_analyze
from src.returns import growth_equity_returns
from src.sensitivity import sensitivity_grid
from src.sp500 import list_sectors, load_sp500
from src.sp500 import search as sp500_search
from src.tam import bottom_up_tam
from src.valuation import COMPANIES_DIR, evaluate, load_company

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Jinja2Templates(directory=str(ROOT / "app" / "templates"))
DEFAULT_UNIVERSE = "saas"
SP500_TABLE_LIMIT = 50

app = FastAPI(title="public-private-eval")


def list_companies() -> list[str]:
    return sorted(p.stem for p in COMPANIES_DIR.glob("*.yaml"))


def save_company(name: str, data: dict) -> None:
    COMPANIES_DIR.mkdir(parents=True, exist_ok=True)
    with open(COMPANIES_DIR / f"{name}.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False)


def _slugify(name: str) -> str:
    slug = "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "new-company"


def _float_or_none(value: str) -> float | None:
    value = (value or "").strip()
    return float(value) if value else None


def _get_comps(company: dict, universe: str) -> list[dict]:
    tickers = company.get("comps") or []
    if tickers:
        return fetch_tickers(tickers)
    return fetch_universe(universe)


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    companies = [(slug, load_company(slug)) for slug in list_companies()]
    return TEMPLATES.TemplateResponse(request, "dashboard.html", {"companies": companies})


@app.get("/compare", response_class=HTMLResponse)
def compare(request: Request, companies: list[str] = Query(default=[]), tickers: str = ""):
    all_slugs = list_companies()
    ticker_list = [t.strip().upper() for t in tickers.split(",") if t.strip()]

    rows = []
    used_comps = []
    for slug in companies:
        if slug not in all_slugs:
            continue
        company = load_company(slug)
        comps = _get_comps(company, DEFAULT_UNIVERSE)
        used_comps.extend(comps)
        rows.append(private_snapshot(slug, company, comps))

    raw_public = fetch_tickers(ticker_list) if ticker_list else []
    public_rows = [public_snapshot(c) for c in raw_public]
    rows.extend(public_rows)

    quarterly = quarterly_table(public_rows, raw_public) if public_rows else {"tickers": [], "rows": [], "approximate": False}

    all_companies_named = [(slug, load_company(slug)) for slug in all_slugs]
    return TEMPLATES.TemplateResponse(
        request,
        "compare.html",
        {
            "all_companies": all_companies_named,
            "selected_companies": companies,
            "tickers": tickers,
            "rows": rows,
            "quarterly": quarterly,
            "data_status": data_status(list({c["ticker"]: c for c in used_comps + raw_public}.values())),
        },
    )


@app.get("/public-companies", response_class=HTMLResponse)
def public_companies(request: Request):
    return TEMPLATES.TemplateResponse(request, "public_companies.html", {"sectors": list_sectors()})


@app.get("/public-companies/table", response_class=HTMLResponse)
def public_companies_table(request: Request, q: str = "", sector: str = ""):
    companies = load_sp500()
    results = sp500_search(companies, query=q, sector=sector)
    return TEMPLATES.TemplateResponse(
        request,
        "_sp500_table.html",
        {"results": results, "total": len(companies), "sector": sector, "limit": SP500_TABLE_LIMIT, "company_name": None},
    )


@app.post("/companies")
def create_company(name: str = Form(...), sector: str = Form(""), business_model: str = Form("")):
    slug = _slugify(name)
    data = {
        "name": name,
        "sector": sector or None,
        "business_model": business_model or None,
        "arr": 0,
        "revenue_growth": 0.0,
        "gross_margin": None,
        "fcf_margin": None,
        "tam": None,
        "last_round": {},
        "comps": [],
        "notes": {"moat": "", "management": ""},
    }
    save_company(slug, data)
    return RedirectResponse(f"/companies/{slug}", status_code=303)


@app.get("/companies/{name}", response_class=HTMLResponse)
def company_detail(request: Request, name: str):
    company = load_company(name)
    return TEMPLATES.TemplateResponse(
        request,
        "company_detail.html",
        {
            "name": name,
            "company": company,
            "default_universe": DEFAULT_UNIVERSE,
            "ai_accel_default": DEFAULT_AI_ACCEL,
            "sectors": list_sectors(),
        },
    )


@app.post("/companies/{name}")
def update_company(
    name: str,
    sector: str = Form(""),
    business_model: str = Form(""),
    arr: str = Form("0"),
    revenue_growth: str = Form("0"),
    gross_margin: str = Form(""),
    fcf_margin: str = Form(""),
    tam: str = Form(""),
    comps: str = Form(""),
    last_round_valuation: str = Form(""),
    last_round_date: str = Form(""),
    moat: str = Form(""),
    management: str = Form(""),
):
    company = load_company(name)
    last_round_val = _float_or_none(last_round_valuation)
    company.update(
        {
            "sector": sector or None,
            "business_model": business_model or None,
            "arr": _float_or_none(arr) or 0,
            "revenue_growth": _float_or_none(revenue_growth) or 0.0,
            "gross_margin": _float_or_none(gross_margin),
            "fcf_margin": _float_or_none(fcf_margin),
            "tam": _float_or_none(tam),
            "comps": [t.strip().upper() for t in comps.split(",") if t.strip()],
            "last_round": {"valuation": last_round_val, "date": last_round_date} if last_round_val else {},
            "notes": {"moat": moat, "management": management},
        }
    )
    save_company(name, company)
    return RedirectResponse(f"/companies/{name}", status_code=303)


@app.get("/companies/{name}/suggest-comps", response_class=HTMLResponse)
def suggest_comps_partial(request: Request, name: str, universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    suggestions = suggest_comps(company, universe_name=universe)
    return TEMPLATES.TemplateResponse(
        request,
        "_suggest_comps.html",
        {"name": name, "suggestions": suggestions, "data_status": data_status(fetch_universe(universe))},
    )


@app.post("/companies/{name}/comps/add")
def add_comp(name: str, ticker: str = Form(...)):
    company = load_company(name)
    comps = company.get("comps") or []
    if ticker.upper() not in comps:
        comps.append(ticker.upper())
    company["comps"] = comps
    save_company(name, company)
    return RedirectResponse(f"/companies/{name}", status_code=303)


@app.get("/companies/{name}/sp500-search", response_class=HTMLResponse)
def company_sp500_search(request: Request, name: str, q: str = "", sector: str = ""):
    companies = load_sp500()
    # Unlike the standalone browse page, this widget sits inline in a form.
    # Defaulting to all 503 rows makes the section ~5000px tall and buries
    # Valuation/Growth trajectory below it -- require some input first.
    if not q and not sector:
        return TEMPLATES.TemplateResponse(
            request, "_sp500_table.html", {"results": [], "total": len(companies), "sector": sector, "limit": 0, "company_name": name, "prompt": True}
        )
    results = sp500_search(companies, query=q, sector=sector)
    return TEMPLATES.TemplateResponse(
        request,
        "_sp500_table.html",
        {"results": results, "total": len(companies), "sector": sector, "limit": 15, "company_name": name},
    )


@app.get("/companies/{name}/valuation", response_class=HTMLResponse)
def valuation_partial(request: Request, name: str, universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    comps = _get_comps(company, universe)
    result = evaluate(company, comps)
    return TEMPLATES.TemplateResponse(
        request,
        "_valuation.html",
        {"name": name, "company": company, "result": result, "universe": universe, "data_status": data_status(comps)},
    )


@app.get("/companies/{name}/regression-chart.png")
def regression_chart_png(name: str, universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    comps = _get_comps(company, universe)
    result = evaluate(company, comps)
    png = regression_chart(
        result["comps"], company.get("revenue_growth"), company.get("fcf_margin"), result["implied_multiple"]
    )
    return Response(content=png, media_type="image/png")


def _status_with_target(universe_comps: list[dict], target_comp: dict | None) -> dict:
    """Data status for the universe plus a target that may sit outside it."""
    comps = {c["ticker"]: c for c in universe_comps}
    if target_comp:
        comps[target_comp["ticker"]] = target_comp
    return data_status(list(comps.values()))


def _trajectory_context(name: str, target: str, ai_accel: float, universe: str) -> dict:
    company = load_company(name)
    universe_comps = enrich_universe(fetch_universe(universe))
    candidate_targets = company.get("comps") or [c["ticker"] for c in universe_comps]
    target_comp = resolve_target(company, universe_comps, target)

    context = {
        "name": name,
        "target": target_comp["ticker"] if target_comp else target.upper(),
        "data_status": _status_with_target(universe_comps, target_comp),
        "ai_accel": ai_accel,
        "universe": universe,
        "candidate_targets": candidate_targets,
    }
    if target_comp is None or not target_comp.get("revenue_ttm") or not company.get("arr") or company.get("revenue_growth") is None:
        context["error"] = "Missing data to project a trajectory (need arr, revenue_growth, and a valid target comp)."
        return context

    result = project_both_scenarios(
        company["arr"], company["revenue_growth"], target_comp["revenue_ttm"], universe_comps, ai_accel=ai_accel
    )
    context["result"] = result
    return context


@app.get("/companies/{name}/trajectory", response_class=HTMLResponse)
def trajectory_partial(
    request: Request, name: str, target: str = "", ai_accel: float = DEFAULT_AI_ACCEL, universe: str = DEFAULT_UNIVERSE
):
    context = _trajectory_context(name, target, ai_accel, universe)
    return TEMPLATES.TemplateResponse(request, "_trajectory.html", context)


@app.get("/companies/{name}/trajectory-chart.png")
def trajectory_chart_png(name: str, target: str, ai_accel: float = DEFAULT_AI_ACCEL, universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    universe_comps = enrich_universe(fetch_universe(universe))
    target_comp = resolve_target(company, universe_comps, target)
    if target_comp is None or not target_comp.get("revenue_ttm"):
        return Response(status_code=404)
    result = project_both_scenarios(
        company["arr"], company["revenue_growth"], target_comp["revenue_ttm"], universe_comps, ai_accel=ai_accel
    )
    png = trajectory_chart(result, target.upper())
    return Response(content=png, media_type="image/png")


MODEL_LIST = [
    ("retention", "Cohort Retention (NRR/GRR)", "Net/Gross Revenue Retention from the trailing-12mo ARR bridge."),
    ("cac", "CAC Efficiency & Payback", "CAC, LTV, LTV:CAC, payback period, Magic Number."),
    ("arr-build", "ARR Build", "New Logo / Expansion / Contraction / Churn bridge, plus a forward projection."),
    ("returns", "Growth Equity IRR/MOIC", "Entry (valuation.py) + hold period/exit (growth.py), chained into returns."),
    ("dcf", "Discounted Cash Flow", "Projected FCF discounted at a comp-built WACC, multiple-based terminal value."),
    ("forecast", "Forward P&L", "Simplified revenue → gross profit → FCF projection (not a full 3-statement model)."),
    ("precedent", "Precedent Transactions", "Median EV/Revenue from manually-entered M&A deals."),
    ("sensitivity", "Scenario & Sensitivity", "IRR/MOIC grid across growth-rate and exit-multiple assumptions."),
    ("tam", "TAM (bottom-up)", "Target customers × ACV, compared against the top-down TAM estimate."),
    ("funnel", "Sales Pipeline & Funnel", "Stage-to-stage conversion, implied new ARR vs. the stated ARR bridge."),
]


@app.get("/companies/{name}/models", response_class=HTMLResponse)
def models_hub(request: Request, name: str):
    company = load_company(name)
    return TEMPLATES.TemplateResponse(request, "models_hub.html", {"name": name, "company": company, "models": MODEL_LIST})


@app.get("/companies/{name}/models/retention", response_class=HTMLResponse)
def model_retention(request: Request, name: str):
    company = load_company(name)
    arr_bridge = company.get("arr_bridge") or {}
    result = compute_retention(arr_bridge)
    note = nrr_benchmark_note(result.get("nrr"))
    return TEMPLATES.TemplateResponse(request, "models_retention.html", {"name": name, "company": company, "result": result, "note": note})


@app.get("/companies/{name}/models/cac", response_class=HTMLResponse)
def model_cac(request: Request, name: str):
    company = load_company(name)
    result = compute_cac_ltv(company)
    note = cac_benchmark_note(result.get("ltv_cac_ratio"), result.get("payback_months"))
    return TEMPLATES.TemplateResponse(request, "models_cac.html", {"name": name, "company": company, "result": result, "note": note})


@app.get("/companies/{name}/models/arr-build", response_class=HTMLResponse)
def model_arr_build(request: Request, name: str, periods: int = 3, decay: float = 0.0):
    company = load_company(name)
    arr_bridge = company.get("arr_bridge") or {}
    bridge = arr_bridge_table(arr_bridge)
    projection = project_arr(arr_bridge, periods=periods, decay=decay)
    return TEMPLATES.TemplateResponse(
        request, "models_arr_build.html", {"name": name, "company": company, "bridge": bridge, "projection": projection, "periods": periods, "decay": decay}
    )


@app.get("/companies/{name}/models/returns", response_class=HTMLResponse)
def model_returns(request: Request, name: str, target: str = "", universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    universe_comps = enrich_universe(fetch_universe(universe))
    target_comp = resolve_target(company, universe_comps, target)
    candidate_targets = company.get("comps") or [c["ticker"] for c in universe_comps]

    context = {"name": name, "company": company, "target": target_comp["ticker"] if target_comp else "", "candidate_targets": candidate_targets, "universe": universe, "data_status": _status_with_target(universe_comps, target_comp)}
    if target_comp is None or not target_comp.get("revenue_ttm") or not company.get("arr") or company.get("revenue_growth") is None:
        context["error"] = "Missing data (arr, revenue_growth, or a valid target comp) to compute returns."
        return TEMPLATES.TemplateResponse(request, "models_returns.html", context)

    comps = _get_comps(company, universe)
    val_result = evaluate(company, comps)
    growth_result = project_both_scenarios(company["arr"], company["revenue_growth"], target_comp["revenue_ttm"], universe_comps)
    result = growth_equity_returns(company, val_result, growth_result, target_comp)
    if result["entry_value"] is None or result["exit_multiple"] is None:
        context["error"] = "Missing an entry value (implied valuation / last round) or the target comp's EV/Revenue."
        return TEMPLATES.TemplateResponse(request, "models_returns.html", context)
    context["result"] = result
    context["growth_result"] = growth_result
    return TEMPLATES.TemplateResponse(request, "models_returns.html", context)


@app.get("/companies/{name}/models/dcf", response_class=HTMLResponse)
def model_dcf(request: Request, name: str, target: str = "", years: int = DEFAULT_YEARS, terminal_margin: float = DEFAULT_TERMINAL_FCF_MARGIN, universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    universe_comps = enrich_universe(fetch_universe(universe))
    target_comp = resolve_target(company, universe_comps, target)
    candidate_targets = company.get("comps") or [c["ticker"] for c in universe_comps]

    context = {"name": name, "company": company, "target": target_comp["ticker"] if target_comp else "", "candidate_targets": candidate_targets, "years": years, "terminal_margin": terminal_margin, "data_status": _status_with_target(universe_comps, target_comp)}
    if target_comp is None or not target_comp.get("ev_revenue"):
        context["error"] = "Missing a valid target comp (with a computable EV/Revenue) to set the terminal multiple."
        return TEMPLATES.TemplateResponse(request, "models_dcf.html", context)

    result = run_dcf(company, universe_comps, exit_multiple=target_comp["ev_revenue"], years=years, terminal_fcf_margin=terminal_margin)
    context["result"] = result
    return TEMPLATES.TemplateResponse(request, "models_dcf.html", context)


@app.get("/companies/{name}/models/forecast", response_class=HTMLResponse)
def model_forecast(request: Request, name: str, years: int = DEFAULT_YEARS, universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    universe_comps = enrich_universe(fetch_universe(universe))
    result = private_forward_pl(company, universe_comps, years=years)
    comp_snapshots = [public_comp_snapshot(c) for c in universe_comps[:5]]
    return TEMPLATES.TemplateResponse(request, "models_forecast.html", {"name": name, "company": company, "result": result, "years": years, "comp_snapshots": comp_snapshots, "data_status": data_status(universe_comps)})


@app.get("/companies/{name}/models/precedent", response_class=HTMLResponse)
def model_precedent(request: Request, name: str):
    company = load_company(name)
    result = precedent_analyze(company)
    return TEMPLATES.TemplateResponse(request, "models_precedent.html", {"name": name, "company": company, "result": result})


@app.get("/companies/{name}/models/sensitivity", response_class=HTMLResponse)
def model_sensitivity(request: Request, name: str, target: str = "", entry: str = "", universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    universe_comps = enrich_universe(fetch_universe(universe))
    target_comp = resolve_target(company, universe_comps, target)
    candidate_targets = company.get("comps") or [c["ticker"] for c in universe_comps]

    entry_value = _float_or_none(entry)
    if entry_value is None:
        comps = _get_comps(company, universe)
        val_result = evaluate(company, comps)
        if val_result.get("implied_valuation_low") is not None:
            entry_value = (val_result["implied_valuation_low"] + val_result["implied_valuation_high"]) / 2
        else:
            entry_value = (company.get("last_round") or {}).get("valuation")

    context = {"name": name, "company": company, "target": target_comp["ticker"] if target_comp else "", "candidate_targets": candidate_targets, "entry_value": entry_value, "data_status": _status_with_target(universe_comps, target_comp)}
    if target_comp is None or entry_value is None:
        context["error"] = "Missing a valid target comp or an entry value (implied valuation / last round) to build the grid."
        return TEMPLATES.TemplateResponse(request, "models_sensitivity.html", context)

    result = sensitivity_grid(company, universe_comps, target_comp, entry_value)
    context["result"] = result
    return TEMPLATES.TemplateResponse(request, "models_sensitivity.html", context)


@app.get("/companies/{name}/models/tam", response_class=HTMLResponse)
def model_tam(request: Request, name: str):
    company = load_company(name)
    result = bottom_up_tam(company)
    return TEMPLATES.TemplateResponse(request, "models_tam.html", {"name": name, "company": company, "result": result})


@app.get("/companies/{name}/models/funnel", response_class=HTMLResponse)
def model_funnel(request: Request, name: str):
    company = load_company(name)
    result = analyze_funnel(company)
    return TEMPLATES.TemplateResponse(request, "models_funnel.html", {"name": name, "company": company, "result": result})


@app.get("/companies/{name}/memo", response_class=HTMLResponse)
def memo(request: Request, name: str, target: str = "", ai_accel: float = DEFAULT_AI_ACCEL, universe: str = DEFAULT_UNIVERSE):
    company = load_company(name)
    comps = _get_comps(company, universe)
    result = evaluate(company, comps)
    trajectory = _trajectory_context(name, target, ai_accel, universe)
    return TEMPLATES.TemplateResponse(
        request,
        "memo.html",
        {"name": name, "company": company, "result": result, "trajectory": trajectory, "universe": universe, "data_status": data_status(comps)},
    )
