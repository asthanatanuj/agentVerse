"""Management guidance: Runware extraction (verified), valuation bridge and scorecard (deterministic Python).

A guidance item is kept only if its quote appears verbatim in the source text. Its low/high numbers are used
only if those numbers also appear in the quote; otherwise the item stays qualitative and is not modeled.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from shared import config
from shared.schemas import quote_in

METRICS = {"revenue", "eps", "gross_margin", "operating_margin", "other"}
PERIODS = {"quarter", "year", "unknown"}

SYSTEM = (
    "Extract forward-looking management guidance (outlook, targets, ranges) from this earnings release or call "
    "transcript. Do not infer or calculate. For each item return metric (revenue | eps | gross_margin | "
    "operating_margin | other), period_type (quarter | year | unknown), low and high as plain numbers in base units "
    "(revenue in US dollars, e.g. 1200000000 for $1.2 billion; eps in dollars per share; margins in percent, e.g. 45.5), "
    "or null if not numeric, a one-line statement, and quote copied VERBATIM from the text. "
    'Return {"guidance":[{"metric":str,"period_type":str,"low":number|null,"high":number|null,'
    '"statement":str,"quote":str}]}. Return {"guidance":[]} if there is none.')

KEYWORDS = re.compile(r"outlook|guidance|expect|anticipate|forecast|range of|full[- ]year|next quarter", re.I)


def focus(text: str, limit: int = 30000) -> str:
    """Keep long releases within budget: the opening plus windows around guidance keywords."""
    if len(text) <= limit:
        return text
    parts, used = [text[:4000]], 4000
    last_end = 4000
    for m in KEYWORDS.finditer(text, 4000):
        a, b = max(last_end, m.start() - 600), min(len(text), m.end() + 900)
        if b <= last_end:
            continue
        parts.append(text[a:b])
        used += b - a
        last_end = b
        if used >= limit:
            break
    return "\n...\n".join(parts)


def _f(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _nums(s: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]


def _scales(metric):
    return (1, 1e3, 1e6, 1e9, 1e12) if metric == "revenue" else (1,)


def _close(a, b, tol=0.005):
    return bool(a) and bool(b) and abs(a - b) / abs(b) < tol


def number_in_quote(val: float, quote: str, metric: str) -> bool:
    return any(_close(n * sc, val) for n in _nums(quote) for sc in _scales(metric))


PLUS_MINUS = re.compile(r"(?:plus\s+or\s+minus|\+/-|±)\s*(\d+(?:\.\d+)?)\s*%", re.I)


def verify_range(low, high, quote: str, metric: str):
    """Return (low, high, verified). Handles explicit ranges and 'X, plus or minus N%' (e.g. NVIDIA's
    "Revenue is expected to be $130.0 billion, plus or minus 3%"), expanding the latter to X*(1-N%)..X*(1+N%)."""
    if low is None:
        return None, None, False
    m = PLUS_MINUS.search(quote)
    if m:
        p = float(m.group(1)) / 100
        for n in _nums(quote):
            for sc in _scales(metric):
                c = n * sc
                if (_close(low, c) and _close(high, c)) or (_close(low, c * (1 - p)) and _close(high, c * (1 + p))):
                    return c * (1 - p), c * (1 + p), True
    if number_in_quote(low, quote, metric) and number_in_quote(high, quote, metric):
        return (low, high, True) if low <= high else (high, low, True)
    return None, None, False


def extract(client, text: str) -> list[dict]:
    res = client.chat_json(SYSTEM, focus(text))
    out = []
    for g in res.get("guidance", []):
        if not isinstance(g, dict):
            continue
        q = str(g.get("quote", ""))
        if not quote_in(q, text):
            continue  # hallucinated or paraphrased quote: drop
        metric = str(g.get("metric", "other")).lower()
        metric = metric if metric in METRICS else "other"
        pt = str(g.get("period_type", "unknown")).lower()
        pt = pt if pt in PERIODS else "unknown"
        low, high = _f(g.get("low")), _f(g.get("high"))
        low, high = (low if low is not None else high), (high if high is not None else low)
        low, high, ok = verify_range(low, high, q, metric)
        out.append({"metric": metric, "period_type": pt, "low": low, "high": high,
                    "numbers_verified": ok, "statement": str(g.get("statement", ""))[:300], "quote": q})
    return out


# ---------- bridge: guidance -> scenario assumptions ----------
SPREAD = 0.04  # bear/bull sit this far below/above the guidance-implied growth
# One quarter's guided growth becomes the starting growth of a 5-year fade, so extreme values are bounded.
GROWTH_CAP, GROWTH_FLOOR = 0.40, -0.20


def implied_revenue_growth(g: dict, rev_q: list[dict], rev_a: list[dict]):
    mid = (g["low"] + g["high"]) / 2
    base = None
    if g["period_type"] == "quarter" and rev_q:
        # next quarter ends ~91 days after the latest reported one; compare with the quarter one year before it
        year_ago = date.fromisoformat(rev_q[0]["end"]) + timedelta(days=91 - 364)
        base = next((p for p in rev_q if abs((date.fromisoformat(p["end"]) - year_ago).days) <= 20), None)
        label = "same quarter last year"
        if not base:
            return None
    elif g["period_type"] == "year" and rev_a:
        base, label = rev_a[0], "last fiscal year"
    else:
        return None
    return mid / base["val"] - 1, base, label


def bridge(scenarios, guidance: list[dict], rev_q: list[dict], rev_a: list[dict], locked: set[str]) -> list[dict]:
    """Mutates `scenarios` growth from the first usable revenue guidance (annual preferred). Returns the audit trail."""
    entries, modeled = [], False
    ordered = sorted(guidance, key=lambda g: (g["metric"] != "revenue", g["period_type"] != "year"))
    for g in ordered:
        entry = {"metric": g["metric"], "statement": g["statement"], "quote": g["quote"]}
        r = implied_revenue_growth(g, rev_q, rev_a) if g["metric"] == "revenue" and g["low"] is not None else None
        if modeled or r is None:
            entry["effect"] = ("not modeled (only one revenue guide drives assumptions)" if modeled and r else
                               "noted, not modeled")
            entries.append(entry)
            continue
        raw, base, label = r
        growth = max(GROWTH_FLOOR, min(GROWTH_CAP, raw))
        changes = []
        for s in scenarios:
            if s.name.lower() in locked:
                continue
            new = round(growth + {"Bear": -SPREAD, "Base": 0.0, "Bull": SPREAD}[s.name], 4)
            changes.append({"case": s.name, "assumption": "growth", "before": s.growth, "after": new})
            s.growth = new
        entry.update(effect="modeled", implied_revenue_growth=round(growth, 4),
                     implied_revenue_growth_raw=round(raw, 4), capped=growth != raw,
                     guidance_low=g["low"], guidance_high=g["high"], guidance_midpoint=(g["low"] + g["high"]) / 2,
                     compared_to={"label": label, "period_end": base["end"], "value": base["val"]}, changes=changes)
        entries.append(entry)
        modeled = True
    return entries


# ---------- scorecard: did management deliver? ----------
def _path(ticker: str):
    return config.CACHE_DIR / f"earningsiq_guidance_{ticker}.json"


def _load(ticker):
    try:
        return json.loads(_path(ticker).read_text())
    except (OSError, ValueError):
        return []


def _save(ticker, hist):
    try:
        _path(ticker).parent.mkdir(parents=True, exist_ok=True)
        _path(ticker).write_text(json.dumps(hist, indent=1))
    except OSError:
        pass


def scorecard(ticker: str, guidance: list[dict], series: dict, latest_q_end: str | None,
              latest_a_end: str | None, prior: list[dict] | None = None) -> dict:
    """series maps (metric, period_type) -> actuals newest first. Saves new numeric guidance for later grading.

    `prior` lets callers seed history (e.g. last quarter's guidance) as dicts with
    metric, period_type, low, high, quote, target_end.
    """
    hist = _load(ticker)
    known = {h["quote"] for h in hist}
    for p in prior or []:
        if isinstance(p, dict) and p.get("quote") not in known and p.get("target_end") and _f(p.get("low")) is not None:
            hist.append({"metric": p.get("metric", "revenue"), "period_type": p.get("period_type", "quarter"),
                         "low": _f(p["low"]), "high": _f(p.get("high", p["low"])), "quote": p["quote"],
                         "target_end": p["target_end"], "issued_after": p.get("issued_after", "supplied")})
            known.add(p["quote"])
    for h in hist:
        if h.get("grade"):
            continue
        acts = series.get((h["metric"], h["period_type"]))
        if not acts:
            continue
        tol = 25 if h["period_type"] == "quarter" else 40
        t = date.fromisoformat(h["target_end"])
        act = next((a for a in acts if abs((date.fromisoformat(a["end"]) - t).days) <= tol), None)
        if act:
            v = act["val"]
            h.update(actual=v, actual_period=act["end"],
                     grade="beat" if v > h["high"] else "missed" if v < h["low"] else "met")
    for g in guidance:
        key = (g["metric"], g["period_type"])
        anchor = latest_q_end if g["period_type"] == "quarter" else latest_a_end
        if g["low"] is None or g["quote"] in known or key not in series or not anchor:
            continue
        days = 91 if g["period_type"] == "quarter" else 365
        hist.append({"metric": g["metric"], "period_type": g["period_type"], "low": g["low"], "high": g["high"],
                     "quote": g["quote"], "issued_after": anchor,
                     "target_end": (date.fromisoformat(anchor) + timedelta(days=days)).isoformat()})
        known.add(g["quote"])
    _save(ticker, hist)
    graded = [h for h in hist if h.get("grade")]
    n = {k: sum(h["grade"] == k for h in graded) for k in ("beat", "met", "missed")}
    total = sum(n.values())
    return {"graded": graded, "counts": n, "hit_rate": (n["beat"] + n["met"]) / total if total else None,
            "pending": [h for h in hist if not h.get("grade")],
            "note": "Guidance saved now is graded automatically once the targeted period is reported."}
