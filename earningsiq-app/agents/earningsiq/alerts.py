"""Agent subscriptions: other agents subscribe to a ticker and get the updated valuation when a new filing lands.

Triggers on a new 10-Q, 10-K or 8-K with Item 2.02 (results of operations). Subscribing records the current
latest filing, so only filings that appear afterwards trigger an alert.
"""
from __future__ import annotations

import json

from shared import config


def _path():
    return config.CACHE_DIR / "earningsiq_subscriptions.json"


def _load() -> dict:
    try:
        return json.loads(_path().read_text())
    except (OSError, ValueError):
        return {}


def _save(d: dict):
    try:
        _path().parent.mkdir(parents=True, exist_ok=True)
        _path().write_text(json.dumps(d, indent=1))
    except OSError:
        pass


def is_trigger(f: dict) -> bool:
    return f["form"] in ("10-Q", "10-K") or (f["form"] == "8-K" and "2.02" in (f.get("items") or ""))


def latest_trigger(sec, cik: str) -> dict | None:
    return next((f for f in sec.recent_filings(cik) if is_trigger(f)), None)


def subscribe(sender: str, ticker: str, sec) -> str:
    found = sec.ticker_to_cik(ticker)
    if not found:
        return f"Ticker {ticker} not found in SEC records."
    cik, title = found
    d = _load()
    entry = d.setdefault(ticker, {"cik": cik, "company": title, "subscribers": [], "last_accession": None})
    if entry["last_accession"] is None:
        lt = latest_trigger(sec, cik)
        entry["last_accession"] = lt["accession"] if lt else None
    if sender not in entry["subscribers"]:
        entry["subscribers"].append(sender)
    _save(d)
    return (f"Subscribed to {title} ({ticker}). You'll get an updated EarningsIQ valuation (report + JSON) when a new "
            f"10-Q, 10-K or earnings 8-K is filed. Send `unsubscribe {ticker}` to stop, or `test alert {ticker}` to "
            "preview one now.")


def unsubscribe(sender: str, ticker: str) -> str:
    d = _load()
    e = d.get(ticker)
    if not e or sender not in e["subscribers"]:
        return f"You were not subscribed to {ticker}."
    e["subscribers"].remove(sender)
    if not e["subscribers"]:
        d.pop(ticker)
    _save(d)
    return f"Unsubscribed from {ticker}."


def subscriptions_for(sender: str) -> list[str]:
    return [t for t, e in _load().items() if sender in e["subscribers"]]


def due(sec) -> list[tuple[str, dict, list[str]]]:
    """Tickers with a new triggering filing since the last check: [(ticker, filing, subscribers)]."""
    d, out = _load(), []
    for ticker, e in d.items():
        try:
            lt = latest_trigger(sec, e["cik"])
        except Exception:
            continue  # SEC hiccup: try again next poll
        if lt and lt["accession"] != e["last_accession"]:
            e["last_accession"] = lt["accession"]
            out.append((ticker, lt, list(e["subscribers"])))
    if out:
        _save(d)
    return out
