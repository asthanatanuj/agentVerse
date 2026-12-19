from datetime import datetime
from zoneinfo import ZoneInfo

from agents.earningsiq.hosted_monitor import calendar_events, filing_events


def test_existing_filing_baseline_then_one_new_alert():
    watch = {"initialized": False, "latest": None}
    account = {"jobs": {}}
    old = {
        "form": "10-Q",
        "filed": "2026-10-21",
        "accession": "old",
        "url": "https://www.sec.gov/old",
    }
    new = {
        "form": "8-K",
        "items": "2.02",
        "filed": "2026-12-16",
        "accession": "new",
        "url": "https://www.sec.gov/new",
    }
    similar = {
        "form": "10-K",
        "filed": "2026-12-17",
        "accession": "follow",
        "url": "https://www.sec.gov/follow",
    }
    filing_events(account, "SYNTH", watch, [old], 100)
    assert not account["jobs"]
    filing_events(account, "SYNTH", watch, [new, old], 200)
    assert list(account["jobs"]) == ["filing:SYNTH:new"]
    filing_events(account, "SYNTH", watch, [similar, new, old], 300)
    assert list(account["jobs"]) == ["filing:SYNTH:new"]
    assert "https://www.sec.gov/new" in account["jobs"]["filing:SYNTH:new"]["message"]


def test_calendar_estimate_and_daily_digest_are_deduplicated():
    state = {"jobs": {}, "watch": {"SYNTH": {}}, "daily": True}
    day = datetime(2026, 12, 17, 9, 0, tzinfo=ZoneInfo("America/New_York"))
    for _ in range(2):
        calendar_events(state, [{"ticker": "SYNTH", "date": "2026-12-18"}], day, 100)
    assert list(state["jobs"]) == ["calendar:SYNTH:2026-12-18", "daily:2026-12-17"]
