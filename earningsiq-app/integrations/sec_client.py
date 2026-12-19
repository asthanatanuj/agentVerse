"""SEC EDGAR client (authoritative source). Requires a descriptive User-Agent."""
from __future__ import annotations

import html
import os
import re

import requests

_TICKERS: dict | None = None


def _hdr() -> dict:
    return {"User-Agent": os.getenv("SEC_USER_AGENT", "AgentVerseTeam contact@example.com")}


def _get(url: str) -> dict:
    r = requests.get(url, headers=_hdr(), timeout=30)
    r.raise_for_status()
    return r.json()


def ticker_to_cik(ticker: str) -> tuple[str, str] | None:
    global _TICKERS
    if _TICKERS is None:
        _TICKERS = _get("https://www.sec.gov/files/company_tickers.json")
    for row in _TICKERS.values():
        if row["ticker"].upper() == ticker.upper():
            return str(row["cik_str"]).zfill(10), row["title"]
    return None


def fetch_facts(cik: str) -> dict:
    return _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")


def recent_filings(cik: str, forms=("10-K", "10-Q", "8-K")) -> list[dict]:
    """Recent filings, newest first. 8-Ks carry `items` (e.g. "2.02,9.01"; 2.02 = results of operations)."""
    r = _get(f"https://data.sec.gov/submissions/CIK{cik}.json")["filings"]["recent"]
    items = r.get("items") or [""] * len(r["form"])
    out = []
    for i, form in enumerate(r["form"]):
        if form in forms:
            acc = r["accessionNumber"][i]
            out.append({"form": form, "filed": r["filingDate"][i], "accession": acc, "items": items[i] or "",
                        "primary_document": r["primaryDocument"][i],
                        "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{r['primaryDocument'][i]}"})
    return out


def latest_filings(cik: str, n: int = 4) -> list[dict]:
    return recent_filings(cik)[:n]


def html_to_text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", h)
    h = re.sub(r"(?s)<[^>]+>", " ", h)
    return re.sub(r"[ \t\r\f\v\xa0]+", " ", html.unescape(h)).strip()


def earnings_release_text(cik: str, filing: dict) -> str:
    """Text of the press release exhibit (EX-99.x) of an 8-K, falling back to the primary document."""
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{filing['accession'].replace('-', '')}/"
    names = [i["name"] for i in _get(base + "index.json")["directory"]["item"]]
    ex = [n for n in names if re.search(r"ex-?99", n, re.I) and n.lower().endswith((".htm", ".html", ".txt"))]
    doc = ex[0] if ex else filing["primary_document"]
    r = requests.get(base + doc, headers=_hdr(), timeout=30)
    r.raise_for_status()
    return html_to_text(r.text)[:80000]
