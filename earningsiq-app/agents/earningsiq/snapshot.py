"""Offline demo mode: real SEC figures saved in snapshots/*.json, served through the same interfaces as the
live SEC client and Runware client. Every number still flows through the normal extraction, validation,
quote verification and valuation code."""
from __future__ import annotations

import json
from pathlib import Path

DIR = Path(__file__).parent / "snapshots"


def available() -> list[str]:
    return sorted(p.stem for p in DIR.glob("*.json"))


def _load(ticker: str) -> dict | None:
    p = DIR / f"{ticker.upper()}.json"
    return json.loads(p.read_text()) if p.exists() else None


class SnapshotSec:
    def __init__(self, ticker: str):
        self.snap = _load(ticker)

    def ticker_to_cik(self, t):
        return (self.snap["cik"], self.snap["title"]) if self.snap and t.upper() == self.snap["ticker"] else None

    def fetch_facts(self, cik):
        return self.snap["facts"]

    def recent_filings(self, cik):
        return list(self.snap["filings"])

    def earnings_release_text(self, cik, filing):
        if not self.snap.get("release_text"):
            raise LookupError("snapshot has no release text")
        return self.snap["release_text"]


class SnapshotClient:
    """Replays the saved guidance extraction; the code still verifies quotes and numbers against the text."""

    def __init__(self, ticker: str):
        self.snap = _load(ticker) or {}

    def available(self):
        return True

    def chat_json(self, system, user, images=None, retries=1):
        return self.snap.get("extraction", {"guidance": []})

    def chat(self, system, user, **kw):
        return "(AI explanation is not available in offline demo mode.)"
