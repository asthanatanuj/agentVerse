"""Cross-check against real filings. Inputs are SEC XBRL values (offline snapshots built by
scripts/build_snapshots.py); expected values are the companies' published earnings releases.

Apple FY2026 Q4 release (Nov 2, 2026): revenue $114.5B up 12% YoY; diluted EPS $2.10 up 14%; gross margin 47.9%;
FY2026 revenue $479B. Independent tally (9to5mac): net profit $30.71B; prior-year Q4 revenue $102.47B, net $27.47B.
NVIDIA Q3 FY2027 release (Nov 17, 2026): revenue $115.8B, up 20% Q/Q and 103% Y/Y;
Q4 FY2027 outlook "Revenue is expected to be $130.0 billion, plus or minus 3%."
"""
import pytest

from agents.earningsiq import core as e
from agents.earningsiq import guidance as gd
from agents.earningsiq.snapshot import SnapshotClient, SnapshotSec

B = 1e9


@pytest.fixture(scope="module")
def aapl():
    s = SnapshotSec("AAPL")
    return s.fetch_facts(None)


@pytest.fixture(scope="module")
def nvda():
    return SnapshotSec("NVDA").fetch_facts(None)


def test_apple_q4_is_derived_not_stale(aapl):
    q = e.quarterly(aapl, "revenue")
    assert q[0]["end"] == "2026-09-26" and q[0]["derived"]  # without derivation this would be the June quarter
    assert q[0]["val"] == 114_477_000_000  # release: $114.5B


def test_apple_fundamentals_match_release(aapl):
    f = e.fundamentals(aapl)
    assert round(f["revenue"]["value"] / B, 1) == 114.5
    assert round(f["revenue"]["yoy_pct"]) == 12                       # "up 12 percent year over year"
    assert round(f["net_income"]["value"] / B, 2) == 30.71           # $30.71B
    assert f["eps"]["value"] == pytest.approx(2.10)                   # "$2.10"
    assert round(f["eps"]["yoy_pct"]) == 14                           # "up 14 percent"
    assert f["eps"]["source"]["approximate"] is True
    assert round(f["gross_margin"]["value_pct"], 1) == 47.9           # "47.9 percent"
    ya = e._yago(e.quarterly(aapl, "revenue"), e.quarterly(aapl, "revenue")[0])
    assert round(ya["val"] / B, 2) == 102.47                          # prior-year Q4 revenue
    assert round(e.annual(aapl, "revenue")[0]["val"] / B) == 479      # FY revenue $479B
    assert f["free_cash_flow_annual"]["fcf"] == 145_097_000_000 - 9_041_000_000
    assert f["debt"]["value"] == 78_114_000_000
    assert all(v["status"] != "fail" for v in e.validate(f, aapl))


def test_latest_filed_wins_for_restated_values(aapl):
    d = [p for p in e.instants(aapl, "debt") if p["end"] == "2025-09-27"][0]
    assert d["val"] == 90_678_000_000  # exact 10-K figure beats rounded 10-Q comparative (90,700M)


def test_nvidia_fundamentals_match_release(nvda):
    f = e.fundamentals(nvda)
    assert round(f["revenue"]["value"] / B, 1) == 115.8
    assert round(f["revenue"]["qoq_pct"]) == 20 and round(f["revenue"]["yoy_pct"]) == 103
    assert f["free_cash_flow_annual"]["capex_found"]  # NVIDIA's PaymentsToAcquireProductiveAssets tag
    assert f["free_cash_flow_annual"]["fcf"] == 102_718_000_000 - 6_042_000_000


def test_nvidia_plus_minus_guidance_and_bridge(nvda):
    s = SnapshotSec("NVDA")
    g = gd.extract(SnapshotClient("NVDA"), s.snap["release_text"])
    rev = g[0]
    assert rev["numbers_verified"]
    assert rev["low"] == pytest.approx(126.1 * B) and rev["high"] == pytest.approx(133.9 * B)
    scs = e.default_scenarios()
    br = gd.bridge(scs, g, e.quarterly(nvda, "revenue"), e.annual(nvda, "revenue"), set())
    m = br[0]
    assert m["compared_to"]["period_end"] == "2026-01-25"          # derived Q4 FY26
    assert m["compared_to"]["value"] == 68_127_000_000              # 215,938M - 147,811M
    assert m["implied_revenue_growth_raw"] == pytest.approx(130 / 68.127 - 1, abs=1e-4)
    assert m["capped"] and m["implied_revenue_growth"] == 0.40
    assert br[1]["effect"] == "noted, not modeled"                   # gross margin guide


def test_full_offline_reports_render():
    for t in ("AAPL", "NVDA"):
        d = e.analyze_ticker(t, price=200.0, client=SnapshotClient(t), sec=SnapshotSec(t))
        out = e.render(d)
        assert "Reported results" in out and d["valuation"]["status"] == "ok"
    d = e.analyze_ticker("NVDA", client=SnapshotClient("NVDA"), sec=SnapshotSec("NVDA"))
    assert d["valuation_after"] and "capped to 40.0%" in e.render(d)
