"""Hosted watchlist and filing monitor using the existing SEC parser."""

import asyncio
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from agentiq_notifications import add_job

try:
    from integrations import sec_client
except ImportError:
    import sec_client

DASHBOARD = os.getenv(
    "EARNINGSIQ_DASHBOARD_URL",
    "https://messaging-hay-fishing-collection.trycloudflare.com",
).rstrip("/")
SYMBOL = re.compile(r"[A-Z][A-Z0-9.-]{0,9}")
INTERVAL = 900


def filings_trigger(rows):
    return [
        item
        for item in rows
        if item["form"] in ("10-Q", "10-K")
        or (item["form"] == "8-K" and "2.02" in item.get("items", ""))
    ]


async def command(text, account, now):
    low = text.lower()
    watchlist = account.setdefault("watch", {})
    if low == "show my watchlist":
        return ", ".join(sorted(watchlist)) or "Your watchlist is empty.", False
    if low == "enable daily briefing":
        account["daily"] = True
        return "Daily briefing enabled for the watched tickers.", True
    if low == "disable daily briefing":
        account["daily"] = False
        return "Daily briefing disabled.", True
    if low.startswith("stop watching "):
        symbol = text[len("stop watching ") :].strip().upper()
        if watchlist.pop(symbol, None) is None:
            return "That ticker was not on your watchlist.", False
        for event, job in account["jobs"].items():
            if f":{symbol}:" in event and job["status"] == "pending":
                job["status"] = "cancelled"
        return f"Stopped watching {symbol}.", True
    prefix = next(
        (item for item in ("watch ", "alert me when ") if low.startswith(item)), ""
    )
    if not prefix:
        return None, False
    values = re.sub(r"\s+reports earnings[.!]?$", "", text[len(prefix) :], flags=re.IGNORECASE)
    symbols = [
        value.strip().lstrip("$").upper()
        for value in re.split(r",|\band\b", values, flags=re.IGNORECASE)
    ]
    if (
        not all(SYMBOL.fullmatch(value) for value in symbols)
        or len(watchlist.keys() | set(symbols)) > 6
    ):
        return "Enter up to six ticker symbols, such as Watch NVDA and AAPL.", False
    if "@" not in os.getenv("SEC_USER_AGENT", "") or "example.com" in os.getenv(
        "SEC_USER_AGENT", ""
    ):
        return (
            "The SEC monitor needs its operator contact configured before accepting a watch.",
            False,
        )
    try:
        found = [
            (symbol, await asyncio.to_thread(sec_client.ticker_to_cik, symbol))
            for symbol in symbols
        ]
    except (OSError, ValueError):
        return (
            "The SEC ticker index is unavailable. Your saved watchlist is intact.",
            False,
        )
    for symbol, record in found:
        if record is None:
            return f"No SEC match for {symbol}. Use its trading symbol.", False
    for symbol, (cik, name) in found:
        watchlist.setdefault(
            symbol, {"cik": cik, "name": name, "latest": None, "initialized": False}
        )
    return "Watching " + ", ".join(
        symbols
    ) + ". Existing filings establish the initial baseline.", True


def filing_events(account, symbol, watch, rows, now):
    filings = filings_trigger(rows)
    if not filings:
        return
    latest = filings[0]
    if not watch["initialized"]:
        watch.update(initialized=True, latest=latest["accession"])
        return
    previous = next(
        (i for i, row in enumerate(filings) if row["accession"] == watch["latest"]),
        None,
    )
    # A gap in source history cannot establish which events are new.
    if previous is None:
        watch["latest"] = latest["accession"]
        return
    for filing in reversed(filings[:previous]):
        filed_at = datetime.fromisoformat(filing["filed"]).date()
        recent_day = watch.get("last_event_date")
        if recent_day:
            elapsed = (filed_at - datetime.fromisoformat(recent_day).date()).days
            if 0 <= elapsed <= 4 and (filing["form"] == "8-K") != (
                watch.get("last_event_form") == "8-K"
            ):
                watch["latest"] = filing["accession"]
                continue
        briefing = (
            f"{symbol} · {filing['form']} filed {filing['filed']} · SEC {filing['url']}"
        )
        if not add_job(
            account, f"filing:{symbol}:{filing['accession']}", briefing, now
        ):
            break
        watch.update(
            latest=filing["accession"],
            last_event_date=filing["filed"],
            last_event_form=filing["form"],
        )


def calendar_events(account, events, local, now):
    watched = account.get("watch", {})
    tomorrow = (local.date() + timedelta(days=1)).isoformat()
    today = local.date().isoformat()
    relevant = [row for row in events if row.get("ticker") in watched]
    for row in relevant:
        if row.get("date") == tomorrow:
            ticker = row["ticker"]
            add_job(
                account,
                f"calendar:{ticker}:{tomorrow}",
                f"{ticker} is listed for an estimated earnings date of {tomorrow}. Calendar: {DASHBOARD}",
                now,
            )
    if account.get("daily") and local.hour >= 8:
        schedule = [
            f"{row['ticker']} (calendar estimate {row['date']})"
            for row in relevant
            if row.get("date", "") >= today
        ]
        filings = [
            item["message"]
            for event, item in account["jobs"].items()
            if event.startswith("filing:") and item["at"] >= now - 86400
        ]
        lines = schedule[:4] + filings[-3:]
        if lines:
            add_job(
                account, f"daily:{today}", "Daily briefing · " + "\n".join(lines), now
            )


def make_monitor():
    filing_cache = {}
    calendar = None

    async def monitor(account, now):
        nonlocal calendar
        watchlist = account.get("watch", {})
        if not watchlist or now - account.get("polled_at", 0) < INTERVAL:
            return
        account["polled_at"] = now
        ua = os.getenv("SEC_USER_AGENT", "")
        if "@" in ua and "example.com" not in ua:
            for symbol, watch in list(watchlist.items()):
                cik = watch["cik"]
                if cik not in filing_cache:
                    try:
                        filing_cache[cik] = await asyncio.wait_for(
                            asyncio.to_thread(sec_client.recent_filings, cik), timeout=6
                        )
                    except (OSError, TimeoutError, ValueError, KeyError):
                        filing_cache[cik] = None
                    await asyncio.sleep(0.15)
                if filing_cache[cik] is not None:
                    filing_events(account, symbol, watch, filing_cache[cik], now)
        if calendar is None:
            try:
                async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                    response = await client.get(f"{DASHBOARD}/api/calendar")
                    response.raise_for_status()
                    data = response.json()
                calendar = [] if data.get("stale") else data["events"]
            except (httpx.HTTPError, ValueError, KeyError):
                calendar = []
        local = datetime.fromtimestamp(now, ZoneInfo("America/New_York"))
        calendar_events(account, calendar, local, now)

    return monitor
