"""EarningsIQ: SEC filings -> verified fundamentals -> deterministic bear/base/bull DCF.

Numbers come only from SEC XBRL facts and Python math. Runware (optional) only (a) extracts management
guidance from supplied text, with each quote verified verbatim, and (b) explains the computed figures.
Actuals, guidance and model assumptions are kept in separate sections. Not investment advice.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date

from agents.earningsiq import alerts
from agents.earningsiq import guidance as guidance_mod
from integrations import glasser_client, sec_client
from integrations.runware_client import RunwareClient, RunwareError
from shared.schemas import parse_json_request, with_json

DISCLAIMER = ("Educational research, not investment advice. Scenario values are model outputs under stated "
              "assumptions, not forecasts or price targets. Verify figures against the cited filings.")

CONCEPTS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    "net_income": ["NetIncomeLoss"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    "gross_profit": ["GrossProfit"],
    "op_income": ["OperatingIncomeLoss"],
    "op_cf": ["NetCashProvidedByUsedInOperatingActivities"],
    # Apple tags PaymentsToAcquirePropertyPlantAndEquipment; NVIDIA tags PaymentsToAcquireProductiveAssets
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              "PaymentsToAcquirePropertyPlantAndEquipmentAndIntangibleAssets"],
    "debt": ["LongTermDebt", "LongTermDebtNoncurrent"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
}
UNITS = {"eps": "USD/shares"}
STOP = {"THE", "FOR", "AND", "WITH", "WHAT", "ABOUT", "ANALYZE", "ANALYSIS", "STOCK", "EARNINGS", "VALUATION",
        "DCF", "PLEASE", "COMPANY", "BEAR", "BASE", "BULL", "CASE", "FROM", "LATEST", "SEC", "GROWTH", "WACC",
        "PRICE", "EXPLAIN", "TEST", "ALERT", "JSON", "EPS", "FCF"}


def _d(s: str) -> date:
    return date.fromisoformat(s)


def extract_ticker(text: str) -> str | None:
    m = re.search(r"\$([A-Za-z]{1,5})\b", text)
    if m:
        return m.group(1).upper()
    c = [w for w in re.findall(r"\b[A-Z]{1,5}\b", text) if w not in STOP]
    return c[0] if c else None


# ---------- XBRL extraction ----------
def _points(facts: dict, key: str) -> list[dict]:
    """Points for the candidate concept with the most recent data (companies switch tags over time,
    e.g. a stale RevenueFromContract... series next to a current Revenues series)."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    unit = UNITS.get(key, "USD")
    best = None
    for i, c in enumerate(CONCEPTS[key]):
        node = gaap.get(c)
        if node and unit in node.get("units", {}) and node["units"][unit]:
            pts = node["units"][unit]
            rank = (max(p["end"] for p in pts), -i)
            if best is None or rank > best[0]:
                best = (rank, c, pts)
    return [dict(p, concept=best[1]) for p in best[2]] if best else []


def _latest_filed(pts: list[dict], keyf) -> list[dict]:
    """One point per period; when a period is reported in several filings keep the most recently filed
    (picks up restatements and exact 10-K figures over rounded 10-Q comparatives)."""
    best: dict = {}
    for p in pts:
        k = keyf(p)
        if k not in best or (p.get("filed") or "") > (best[k].get("filed") or ""):
            best[k] = p
    return sorted(best.values(), key=lambda p: p["end"], reverse=True)


def _dur(p) -> int:
    return (_d(p["end"]) - _d(p["start"])).days


def _by_duration(facts: dict, key: str, lo: int, hi: int) -> list[dict]:
    return _latest_filed([p for p in _points(facts, key) if "start" in p and lo <= _dur(p) <= hi], lambda p: p["end"])


def annual(facts, key):
    return _by_duration(facts, key, 350, 380)


def quarterly(facts, key):
    """Discrete quarters. Most filers never tag a standalone fiscal Q4 (it only appears inside the 10-K annual
    total), so Q4 is derived as FY minus the 9-month year-to-date figure and marked as derived."""
    q = _by_duration(facts, key, 80, 100)
    have = {p["end"] for p in q}
    nine = [p for p in _points(facts, key) if "start" in p and 250 <= _dur(p) <= 290]
    nine = _latest_filed(nine, lambda p: (p["start"], p["end"]))
    for fy in annual(facts, key):
        if fy["end"] in have:
            continue
        ytd = next((n for n in nine if abs((_d(n["start"]) - _d(fy["start"])).days) <= 3
                    and 70 <= (_d(fy["end"]) - _d(n["end"])).days <= 110), None)
        if ytd:
            start = date.fromordinal(_d(ytd["end"]).toordinal() + 1).isoformat()
            q.append(dict(fy, start=start, val=fy["val"] - ytd["val"],
                          derived="Q4 = 10-K full year minus 10-Q nine months",
                          approximate=(key == "eps")))  # per-share figures don't subtract exactly
    return sorted(q, key=lambda p: p["end"], reverse=True)


def instants(facts, key) -> list[dict]:
    return _latest_filed([p for p in _points(facts, key) if "start" not in p], lambda p: p["end"])


def cite(p: dict) -> dict:
    c = {"concept": p.get("concept"), "period_end": p["end"], "form": p.get("form"),
         "filed": p.get("filed"), "accession": p.get("accn")}
    if p.get("derived"):
        c["derived"] = p["derived"]
        c["approximate"] = bool(p.get("approximate"))
    return c


def pct(a, b):
    return None if not b else (a - b) / abs(b) * 100


def _yago(series: list[dict], cur: dict):
    return next((x for x in series if 350 <= (_d(cur["end"]) - _d(x["end"])).days <= 380), None)


def fundamentals(facts: dict) -> dict:
    """Reported actuals and period-over-period changes, each with an SEC source citation."""
    out: dict = {}
    for key in ("revenue", "net_income", "eps", "gross_profit", "op_income"):
        q = quarterly(facts, key)
        if len(q) >= 2:
            cur, ya = q[0], _yago(q, q[0])
            out[key] = {"period": cur["end"], "value": cur["val"], "qoq_pct": pct(cur["val"], q[1]["val"]),
                        "yoy_pct": pct(cur["val"], ya["val"]) if ya else None, "source": cite(cur)}
    # margins (percentage-point changes)
    rev = {p["end"]: p["val"] for p in quarterly(facts, "revenue")}
    for key, name in (("gross_profit", "gross_margin"), ("op_income", "operating_margin")):
        s = [(p["end"], p["val"] / rev[p["end"]] * 100) for p in quarterly(facts, key) if rev.get(p["end"])]
        if len(s) >= 2:
            cur = s[0]
            ya = next((x for x in s if 350 <= (_d(cur[0]) - _d(x[0])).days <= 380), None)
            out[name] = {"period": cur[0], "value_pct": cur[1], "qoq_pp": cur[1] - s[1][1],
                         "yoy_pp": cur[1] - ya[1] if ya else None, "derived_from": [key, "revenue"]}
    # balance sheet snapshots
    for key in ("debt", "cash"):
        s = instants(facts, key)
        if s:
            out[key] = {"period": s[0]["end"], "value": s[0]["val"],
                        "change_vs_prior_pct": pct(s[0]["val"], s[1]["val"]) if len(s) > 1 else None,
                        "prior_period": s[1]["end"] if len(s) > 1 else None, "source": cite(s[0])}
    # annual cash flow
    ocf, cap = annual(facts, "op_cf"), annual(facts, "capex")
    if ocf:
        c = next((x for x in cap if x["end"] == ocf[0]["end"]), None)
        fcf = ocf[0]["val"] - (c["val"] if c else 0)
        prev_c = next((x for x in cap if len(ocf) > 1 and x["end"] == ocf[1]["end"]), None)
        pfcf = ocf[1]["val"] - (prev_c["val"] if prev_c else 0) if len(ocf) > 1 else None
        out["free_cash_flow_annual"] = {
            "fiscal_year_end": ocf[0]["end"], "operating_cash_flow": ocf[0]["val"],
            "capex": c["val"] if c else None, "fcf": fcf, "yoy_pct": pct(fcf, pfcf) if pfcf else None,
            "source": cite(ocf[0]), "capex_found": bool(c)}
    return out


def validate(f: dict, facts: dict) -> list[dict]:
    """Sanity checks on extracted metrics before modeling. Any 'fail' blocks the valuation."""
    v = []

    def add(id_, ok, detail):
        v.append({"check": id_, "status": "pass" if ok else "fail", "detail": detail})

    if "revenue" in f:
        add("revenue_positive", f["revenue"]["value"] > 0, f"revenue={f['revenue']['value']}")
    if "revenue" in f and "net_income" in f:
        add("net_income_plausible", abs(f["net_income"]["value"]) <= 3 * f["revenue"]["value"],
            "|net income| <= 3x revenue (guards against unit/scale errors)")
    if "revenue" in f and "gross_profit" in f:
        add("gross_profit_le_revenue", f["gross_profit"]["value"] <= f["revenue"]["value"] * 1.001,
            "gross profit cannot exceed revenue")
    if "net_income" in f and "eps" in f and f["net_income"]["value"] and f["eps"]["value"]:
        add("eps_sign_matches_net_income", (f["net_income"]["value"] > 0) == (f["eps"]["value"] > 0),
            "EPS and net income have the same sign")
    if "free_cash_flow_annual" in f and not f["free_cash_flow_annual"]["capex_found"]:
        v.append({"check": "capex_found", "status": "warn",
                  "detail": "No capex tag matched; FCF equals operating cash flow and may be overstated"})
    return v


# ---------- valuation (deterministic) ----------
@dataclass
class Scenario:
    name: str
    growth: float
    terminal: float
    wacc: float


def default_scenarios() -> list[Scenario]:
    return [Scenario("Bear", 0.02, 0.015, 0.11), Scenario("Base", 0.07, 0.025, 0.09),
            Scenario("Bull", 0.12, 0.030, 0.08)]


def dcf(fcf0: float, s: Scenario, years: int = 5) -> float:
    ev, fcf = 0.0, fcf0
    for t in range(1, years + 1):
        g = s.growth + (s.terminal - s.growth) * (t - 1) / max(1, years - 1)
        fcf *= 1 + g
        ev += fcf / (1 + s.wacc) ** t
    return ev + fcf * (1 + s.terminal) / (s.wacc - s.terminal) / (1 + s.wacc) ** years


def shares_outstanding(facts: dict):
    n = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding")
    if n and "shares" in n.get("units", {}):
        return sorted(n["units"]["shares"], key=lambda p: p["end"])[-1]["val"]
    return None


def valuation(facts: dict, f: dict, scenarios: list[Scenario]) -> dict:
    fc = f.get("free_cash_flow_annual")
    if not fc:
        return {"status": "unavailable", "note": "Annual operating cash flow not found.", "cases": []}
    if fc["fcf"] <= 0:
        return {"status": "not_meaningful", "note": "Trailing free cash flow is not positive.", "cases": []}
    for s in scenarios:
        if s.wacc <= s.terminal:
            s.wacc = s.terminal + 0.02
    sh = shares_outstanding(facts)
    debt, cash = f.get("debt", {}).get("value"), f.get("cash", {}).get("value")
    cases = []
    for s in scenarios:
        ev = dcf(fc["fcf"], s)
        eq = ev - (debt or 0) + (cash or 0) if (debt is not None or cash is not None) else None
        cases.append({"name": s.name, "assumptions": {"growth": s.growth, "terminal_growth": s.terminal,
                                                      "wacc": s.wacc, "years": 5},
                      "enterprise_value": ev, "equity_value": eq,
                      "per_share": (eq if eq is not None else ev) / sh if sh else None,
                      "per_share_basis": "equity (EV - debt + cash)" if eq is not None else "enterprise value"})
    return {"status": "ok", "starting_fcf": fc["fcf"], "fcf_source": fc["source"], "shares": sh,
            "net_debt_adjusted": debt is not None or cash is not None, "cases": cases,
            "label": "MODEL ASSUMPTIONS (defaults unless overridden); not guidance and not reported results"}


def scenarios_from(overrides: dict | None, text: str = "") -> list[Scenario]:
    scs = default_scenarios()
    for s in scs:
        o = (overrides or {}).get(s.name.lower(), {})
        if text and not overrides:
            seg = re.search(rf"{s.name.lower()}[^.;\n]*", text.lower())
            seg = seg.group(0) if seg else ""
            for k, pat in (("growth", r"growth\s*(?:of|=|:)?\s*(-?\d+(?:\.\d+)?)\s*%"),
                           ("wacc", r"(?:wacc|discount(?: rate)?)\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?)\s*%"),
                           ("terminal", r"terminal\s*(?:growth)?\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?)\s*%")):
                m = re.search(pat, seg)
                if m:
                    o[k] = float(m.group(1)) / 100
        s.growth = float(o.get("growth", s.growth))
        s.wacc = float(o.get("wacc", s.wacc))
        s.terminal = float(o.get("terminal", s.terminal))
    return scs


# ---------- reverse DCF ----------
def reverse_dcf(fcf0: float, price: float, shares: float, net_adj: float, wacc: float, terminal: float,
                lo: float = -0.3, hi: float = 0.6) -> dict:
    """Starting FCF growth (fading to terminal over 5 years) that makes model value per share equal `price`."""
    def ps(g):
        return (dcf(fcf0, Scenario("implied", g, terminal, wacc)) + net_adj) / shares

    base = {"price": price, "wacc": wacc, "terminal_growth": terminal}
    if ps(lo) > price:
        return {**base, "implied_growth": None, "note": f"Price is below model value even at {lo:.0%} growth."}
    if ps(hi) < price:
        return {**base, "implied_growth": None, "note": f"Price implies more than {hi:.0%} starting growth."}
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ps(mid) < price else (lo, mid)
    return {**base, "implied_growth": round((lo + hi) / 2, 4), "note": ""}


# ---------- explanation ----------
def explain(client: RunwareClient, data: dict) -> str:
    keys = ("company", "actuals", "valuation", "bridge", "reverse_dcf", "scorecard")
    return client.chat(
        "You are an equity research analyst. In 4 short bullets explain what changed, how guidance moved the "
        "assumptions and what to watch. Use ONLY the numbers in the JSON; no outside facts, forecasts or advice.",
        json.dumps({k: data.get(k) for k in keys}, default=str)[:20000], max_tokens=500)


def extract_guidance(client: RunwareClient, text: str) -> list[dict]:
    return guidance_mod.extract(client, text)


# ---------- rendering ----------
def money(v) -> str:
    if v is None:
        return "n/a"
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(v) >= div:
            return f"${v / div:,.2f}{suf}"
    return f"${v:,.0f}"


def sp(v, pp=False) -> str:
    return "n/a" if v is None else f"{v:+.1f}{'pp' if pp else '%'}"


def pc(v) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


def ps_(v) -> str:
    return f"${v:,.2f}" if v else "n/a"


def gnum(g: dict) -> str:
    if g["low"] is None:
        return ""
    f = (lambda x: money(x)) if g["metric"] == "revenue" else (lambda x: f"${x:.2f}") if g["metric"] == "eps" \
        else (lambda x: f"{x:.1f}%")
    return f" [{f(g['low'])}" + ("" if g["low"] == g["high"] else f" to {f(g['high'])}") + "]"


def render(d: dict) -> str:
    a = d["actuals"]
    L = [f"# EarningsIQ: {d['company']} ({d['ticker']})", ""]
    if d.get("headline"):
        L += [f"**{d['headline']}**", ""]
    L.append("## 1. Reported results (SEC XBRL actuals)")
    names = {"revenue": "Revenue", "net_income": "Net income", "eps": "Diluted EPS",
             "gross_profit": "Gross profit", "op_income": "Operating income"}
    n0 = len(L)
    for k, n in names.items():
        if k in a:
            x, s = a[k], a[k]["source"]
            val = f"${x['value']:.2f}" if k == "eps" else money(x["value"])
            dv = (" (Q4 derived: full year minus nine months" + (", approximate" if s.get("approximate") else "")
                  + ")") if s.get("derived") else ""
            L.append(f"- {n} ({x['period']}): {val}{dv}; QoQ {sp(x['qoq_pct'])}, YoY {sp(x['yoy_pct'])} "
                     f"[{s['form']} filed {s['filed']}" + (f", acc. {s['accession']}]" if s.get('accession') else "]"))
    for k, n in (("gross_margin", "Gross margin"), ("operating_margin", "Operating margin")):
        if k in a:
            L.append(f"- {n} ({a[k]['period']}): {a[k]['value_pct']:.1f}%; QoQ {sp(a[k]['qoq_pp'], True)}, "
                     f"YoY {sp(a[k]['yoy_pp'], True)} (derived)")
    for k, n in (("debt", "Long-term debt"), ("cash", "Cash & equivalents")):
        if k in a:
            L.append(f"- {n} ({a[k]['period']}): {money(a[k]['value'])}; vs {a[k]['prior_period']}: "
                     f"{sp(a[k]['change_vs_prior_pct'])} [{a[k]['source']['form']} {a[k]['source']['accession']}]")
    if "free_cash_flow_annual" in a:
        c = a["free_cash_flow_annual"]
        L.append(f"- FCF, FY ending {c['fiscal_year_end']}: {money(c['fcf'])} (OCF {money(c['operating_cash_flow'])}, "
                 f"capex {money(c['capex'])}); YoY {sp(c['yoy_pct'])} [{c['source']['form']} {c['source']['accession']}]")
    if len(L) == n0:
        L.append("- No discrete quarterly XBRL data found for this company.")
    bad = [v for v in d["validation"] if v["status"] != "pass"]
    L += ["", "Data validation: " + ("all checks passed" if not bad else
          "; ".join(f"{v['check']}: {v['status']} ({v['detail']})" for v in bad))]

    g = d["guidance"]
    L += ["", "## 2. Management guidance (as stated by the company)"]
    if g.get("source"):
        L.append(f"Source: {g['source']}")
    if g["extracted"]:
        for x in g["extracted"]:
            L.append(f"- {x['metric']} ({x['period_type']}){gnum(x)}: {x['statement']} — \"{x['quote']}\"")
    else:
        L.append(f"- {g['note']}")

    v, va, br = d["valuation"], d.get("valuation_after"), d.get("bridge") or []
    L += ["", "## 3. Valuation (model assumptions, not forecasts)"]
    if v["status"] != "ok":
        L.append(f"- {v['note']}")
    else:
        L.append(f"Starting FCF {money(v['starting_fcf'])}; 5-year DCF, growth fades to the terminal rate. "
                 f"Per-share basis: {v['cases'][0]['per_share_basis']}.")
        modeled = [b for b in br if b["effect"] == "modeled"]
        if modeled and va and va["status"] == "ok":
            b = modeled[0]
            L += ["", "### Valuation bridge: what the guidance changed",
                  f"- Guidance: \"{b['quote']}\"",
                  f"- Midpoint {money(b['guidance_midpoint'])} vs {b['compared_to']['label']} "
                  f"({b['compared_to']['period_end']}, {money(b['compared_to']['value'])}) = implied revenue growth "
                  f"{pc(b['implied_revenue_growth_raw'])}"
                  + (f" (capped to {pc(b['implied_revenue_growth'])} for the 5-year model)" if b.get("capped") else ""),
                  *[f"- {c['case']} growth: {pc(c['before'])} -> {pc(c['after'])}" for c in b["changes"]],
                  "", "| Case | Growth before | Growth after | WACC | Value/share before | Value/share after | Change |",
                  "|---|---|---|---|---|---|---|"]
            for cb, ca in zip(v["cases"], va["cases"]):
                ch = (ca["per_share"] / cb["per_share"] - 1) * 100 if cb["per_share"] and ca["per_share"] else None
                L.append(f"| {cb['name']} | {pc(cb['assumptions']['growth'])} | {pc(ca['assumptions']['growth'])} | "
                         f"{pc(ca['assumptions']['wacc'])} | {ps_(cb['per_share'])} | {ps_(ca['per_share'])} | {sp(ch)} |")
        else:
            if br:
                L.append("No numeric revenue guidance could be modeled, so default assumptions are used.")
            L += ["", "| Case | Growth | Terminal | WACC | Enterprise value | Per share |", "|---|---|---|---|---|---|"]
            for c in v["cases"]:
                s = c["assumptions"]
                L.append(f"| {c['name']} | {pc(s['growth'])} | {pc(s['terminal_growth'])} | {pc(s['wacc'])} | "
                         f"{money(c['enterprise_value'])} | {ps_(c['per_share'])} |")
        others = [b for b in br if b["effect"] != "modeled"]
        if others:
            L.append("Other guidance (noted, not modeled): " + "; ".join(f"{b['metric']}: {b['statement']}" for b in others))
        L.append("Override with e.g. `base growth 9% wacc 8.5%`.")

    r = d.get("reverse_dcf")
    if r:
        L += ["", "## 4. Reverse DCF: what the price implies"]
        if r["implied_growth"] is None:
            L.append(f"- At {ps_(r['price'])}: {r['note']}")
        else:
            cases = (va if va and va.get("status") == "ok" else v)["cases"]
            L.append(f"- At {ps_(r['price'])}/share the model implies **{pc(r['implied_growth'])}** starting FCF growth "
                     f"(WACC {pc(r['wacc'])}, terminal {pc(r['terminal_growth'])}).")
            L.append("- Scenario growth for comparison: " +
                     ", ".join(f"{c['name']} {pc(c['assumptions']['growth'])}" for c in cases))
            L.append(f"- Reading: {r['reading']}")

    sc = d.get("scorecard")
    if sc:
        L += ["", "## 5. Guidance scorecard: did management deliver?"]
        if sc["graded"]:
            c = sc["counts"]
            L.append(f"Hit rate {pc(sc['hit_rate'])} (beat {c['beat']}, met {c['met']}, missed {c['missed']})")
            for h in sc["graded"][-6:]:
                f = money if h["metric"] == "revenue" else (lambda x: f"${x:.2f}")
                L.append(f"- {h['metric']} for period ending ~{h['target_end']}: guided {f(h['low'])}–{f(h['high'])}, "
                         f"actual {f(h['actual'])} ({h['actual_period']}) -> **{h['grade']}**")
        else:
            L.append("- No graded guidance yet.")
        if sc["pending"]:
            L.append(f"- {len(sc['pending'])} guidance item(s) saved; graded when the period is reported.")

    if d.get("explanation"):
        L += ["", "## AI explanation of the figures above (Runware)", d["explanation"].strip()]
    if d.get("ai_notes"):
        L += ["", "Notes: " + "; ".join(d["ai_notes"])]
    L += ["", "## Filings", *[f"- {f['form']} filed {f['filed']}: {f['url']}" for f in d["filings"]]]
    L += ["", f"_{DISCLAIMER}_"]
    return "\n".join(L)


# ---------- orchestration ----------
def locked_cases(overrides: dict | None, text: str) -> set[str]:
    """Cases the user set explicitly; guidance never overwrites them."""
    out = {k.lower() for k in (overrides or {})}
    for name in ("bear", "base", "bull"):
        if re.search(rf"{name}[^.;\n]*(growth|wacc|discount|terminal)", text.lower()):
            out.add(name)
    return out


def _reading(implied: float, cases: list[dict]) -> str:
    g = {c["name"]: c["assumptions"]["growth"] for c in cases}
    if implied < g["Bear"]:
        return "the price assumes less growth than even the bear case"
    if implied < g["Base"]:
        return "the price sits between the bear and base cases"
    if implied <= g["Bull"]:
        return "the price sits between the base and bull cases"
    return "the price assumes more growth than the bull case"


def analyze_ticker(ticker, overrides=None, text="", press_text: str | None = None, price: float | None = None,
                   want_explain=False, prior_guidance=None, client: RunwareClient | None = None, sec=None) -> dict:
    sec = sec or sec_client
    found = sec.ticker_to_cik(ticker)
    if not found:
        raise LookupError(f"Ticker {ticker} not found in SEC records")
    cik, title = found
    facts = sec.fetch_facts(cik)
    f = fundamentals(facts)
    val = validate(f, facts)
    blocked = any(v["status"] == "fail" for v in val)
    filings = sec.recent_filings(cik)
    client = client or RunwareClient("earningsiq")
    ai_notes: list[str] = []

    # 1) earnings release -> guidance
    guidance = {"extracted": [], "source": None, "note": "No earnings release found."}
    release_text = press_text
    if press_text:
        guidance["source"] = "text supplied with the request"
    else:
        er = next((x for x in filings if x["form"] == "8-K" and "2.02" in x.get("items", "")), None)
        if er:
            guidance["source"] = f"8-K Item 2.02 filed {er['filed']}: {er['url']}"
            try:
                release_text = sec.earnings_release_text(cik, er)
            except Exception as e:
                ai_notes.append(f"could not fetch earnings release: {type(e).__name__}")
    if release_text:
        if client.available():
            try:
                guidance["extracted"] = guidance_mod.extract(client, release_text)
                guidance["note"] = "No verifiable guidance found in the release."
            except RunwareError as e:
                guidance["note"] = f"Guidance extraction failed: {e}"
        else:
            guidance["note"] = "Guidance extraction needs RUNWARE_API_KEY."

    # 2) scenarios: before = defaults + user overrides; after = guidance-adjusted
    locked = locked_cases(overrides, text)
    before = scenarios_from(overrides, text)
    after = [Scenario(s.name, s.growth, s.terminal, s.wacc) for s in before]
    rev_q, rev_a = quarterly(facts, "revenue"), annual(facts, "revenue")
    br = guidance_mod.bridge(after, guidance["extracted"], rev_q, rev_a, locked)
    modeled = any(b["effect"] == "modeled" for b in br)
    if blocked:
        valuation_ = {"status": "blocked", "note": "Valuation withheld: extracted figures failed validation.", "cases": []}
        valuation_after = None
    else:
        valuation_ = valuation(facts, f, before)
        valuation_after = valuation(facts, f, after) if modeled else None

    # 3) reverse DCF
    rev = None
    if price and valuation_["status"] == "ok" and valuation_["shares"]:
        base = next(s for s in (after if modeled else before) if s.name == "Base")
        net_adj = -(f.get("debt", {}).get("value") or 0) + (f.get("cash", {}).get("value") or 0)
        rev = reverse_dcf(valuation_["starting_fcf"], float(price), valuation_["shares"], net_adj, base.wacc, base.terminal)
        if rev["implied_growth"] is not None:
            rev["reading"] = _reading(rev["implied_growth"], (valuation_after or valuation_)["cases"])
    elif price:
        ai_notes.append("reverse DCF skipped: valuation or share count unavailable")

    # 4) scorecard
    series = {("revenue", "quarter"): rev_q, ("revenue", "year"): rev_a, ("eps", "quarter"): quarterly(facts, "eps")}
    sc = guidance_mod.scorecard(ticker, guidance["extracted"], series, rev_q[0]["end"] if rev_q else None,
                                rev_a[0]["end"] if rev_a else None, prior_guidance)

    final = valuation_after or valuation_
    headline = None
    if final.get("status") == "ok":
        base_case = next(c for c in final["cases"] if c["name"] == "Base")
        headline = f"Base case {ps_(base_case['per_share'])}/share"
        if valuation_after:
            b0 = next(c for c in valuation_["cases"] if c["name"] == "Base")
            if b0["per_share"] and base_case["per_share"]:
                headline += f" ({sp((base_case['per_share'] / b0['per_share'] - 1) * 100)} after latest guidance)"
        if rev and rev.get("implied_growth") is not None:
            headline += f"; price implies {pc(rev['implied_growth'])} growth"

    data = {"ticker": ticker, "company": title, "cik": cik, "as_of": date.today().isoformat(), "headline": headline,
            "actuals": f, "validation": val, "guidance": guidance, "bridge": br,
            "valuation": valuation_, "valuation_after": valuation_after, "reverse_dcf": rev, "scorecard": sc,
            "filings": filings[:5], "supplementary_data": "glasser" if glasser_client.configured() else None,
            "ai_notes": ai_notes, "disclaimer": DISCLAIMER}
    if want_explain and client.available() and f:
        try:
            data["explanation"] = explain(client, data)
        except RunwareError as e:
            ai_notes.append(f"explanation failed: {e}")
    return data


def report(ticker: str, **kw) -> str:
    data = analyze_ticker(ticker, **kw)
    return with_json(render(data), data)


# ---------- chat entry ----------
HELP = ("Send `Analyze $AAPL` (options: `price 190`, `base growth 9% wacc 8.5%`, `explain`), "
        "`subscribe AAPL`, `unsubscribe AAPL`, `test alert AAPL`, `my alerts`, or JSON: "
        '{"ticker":"AAPL","price":190,"assumptions":{"base":{"growth":0.09}},"press_release_text":"...",'
        '"prior_guidance":[...],"explain":true}. Add "action":"subscribe" to subscribe via JSON.')


def parse_price(text: str) -> float | None:
    m = re.search(r"\bprice\s*(?:of|=|:|is)?\s*\$?(\d+(?:\.\d+)?)|\bat\s+\$(\d+(?:\.\d+)?)", text, re.I)
    return float(m.group(1) or m.group(2)) if m else None


def handle(text: str, sender: str = "anon") -> str:
    req = parse_json_request(text) or {}
    low = text.strip().lower()
    action = str(req.get("action", "")).lower()
    m = re.match(r"(subscribe|unsubscribe|test alert)\s+\$?([a-z.]{1,6})\b", low)
    if m and not req:
        action, req = m.group(1).replace(" ", "_"), {"ticker": m.group(2)}
    if low in ("my alerts", "subscriptions", "list alerts"):
        subs = alerts.subscriptions_for(sender)
        return "Your alerts: " + (", ".join(subs) if subs else "none")
    ticker = str(req.get("ticker", "")).upper().lstrip("$") if req else extract_ticker(text)
    if not ticker:
        return "Which company? " + HELP
    try:
        if action == "subscribe":
            return alerts.subscribe(sender, ticker, sec_client)
        if action == "unsubscribe":
            return alerts.unsubscribe(sender, ticker)
        kw = dict(overrides=req.get("assumptions"), text="" if req else text,
                  press_text=req.get("press_release_text"), price=req.get("price") or parse_price(text),
                  want_explain=bool(req.get("explain")) or "explain" in low, prior_guidance=req.get("prior_guidance"))
        out = report(ticker, **kw)
        if action == "test_alert":
            out = f"EarningsIQ alert (TEST, simulated new filing) for {ticker}\n\n" + out
        return out
    except LookupError as e:
        return str(e)


analyze = handle  # backwards-compatible name


def poll() -> list[tuple[str, str]]:
    """Called on an interval by the agent: returns (subscriber address, message) pairs for new filings."""
    out = []
    for ticker, filing, subs in alerts.due(sec_client):
        try:
            body = report(ticker)
        except Exception as e:
            body = f"New filing detected but analysis failed: {type(e).__name__}: {e}"
        msg = f"EarningsIQ alert: new {filing['form']} for {ticker} filed {filing['filed']} ({filing['url']})\n\n{body}"
        out += [(s, msg) for s in subs]
    return out
