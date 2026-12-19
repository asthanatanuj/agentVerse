import pytest

from agents.earningsiq import alerts
from agents.earningsiq import core as e
from agents.earningsiq import guidance as gd
from tests.conftest import FakeClient

M = 1e6


def p(start, end, val, accn="0001-25-000001", form="10-Q"):
    return {"start": start, "end": end, "val": val, "accn": accn, "form": form, "filed": "2025-11-01"}


def inst(end, val):
    return {"end": end, "val": val, "accn": "a", "form": "10-Q", "filed": "2025-11-01"}


def q(vals):
    ends = [("2024-07-01", "2024-09-30"), ("2024-10-01", "2024-12-31"), ("2025-01-01", "2025-03-31"),
            ("2025-04-01", "2025-06-30"), ("2025-07-01", "2025-09-30")]
    return [p(a, b, v) for (a, b), v in zip(ends, vals)]


FACTS = {"facts": {
    "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": "2025-10-20", "val": 1e6}]}}},
    "us-gaap": {
        "Revenues": {"units": {"USD": q([80 * M, 88 * M, 90 * M, 95 * M, 100 * M])}},
        "GrossProfit": {"units": {"USD": q([32 * M, 36 * M, 38 * M, 40 * M, 45 * M])}},
        "NetIncomeLoss": {"units": {"USD": q([10 * M, 11 * M, 11 * M, 12 * M, 15 * M])}},
        "EarningsPerShareDiluted": {"units": {"USD/shares": q([0.5, 0.55, 0.55, 0.6, 0.8])}},
        "LongTermDebt": {"units": {"USD": [inst("2025-06-30", 50 * M), inst("2025-09-30", 40 * M)]}},
        "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [inst("2025-06-30", 20 * M), inst("2025-09-30", 30 * M)]}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
            p("2023-10-01", "2024-09-30", 150 * M, form="10-K"), p("2024-10-01", "2025-09-30", 200 * M, form="10-K")]}},
        "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
            p("2023-10-01", "2024-09-30", 40 * M, form="10-K"), p("2024-10-01", "2025-09-30", 50 * M, form="10-K")]}},
    }}}

RELEASE = ("Acme reported record results. Looking ahead, Acme expects fourth quarter revenue between $100 million "
           "and $110 million. The company also expects gross margin to remain healthy.")
GUIDE_QUOTE = "expects fourth quarter revenue between $100 million and $110 million"


def guide_resp(low=100 * M, high=110 * M):
    return {"guidance": [
        {"metric": "revenue", "period_type": "quarter", "low": low, "high": high, "statement": "Q4 revenue $100-110M",
         "quote": GUIDE_QUOTE},
        {"metric": "gross_margin", "period_type": "unknown", "low": None, "high": None, "statement": "GM healthy",
         "quote": "expects gross margin to remain healthy"},
        {"metric": "eps", "period_type": "year", "low": 9, "high": 9, "statement": "made up",
         "quote": "we will earn nine dollars"}]}


class FakeSec:
    def __init__(self):
        self.filings = [
            {"form": "8-K", "filed": "2025-11-01", "accession": "0001-25-000009", "items": "2.02,9.01",
             "primary_document": "x.htm", "url": "https://sec/8k"},
            {"form": "10-Q", "filed": "2025-11-01", "accession": "0001-25-000001", "items": "",
             "primary_document": "q.htm", "url": "https://sec/10q"}]

    def ticker_to_cik(self, t):
        return ("0000000001", "Acme Corp") if t == "ACME" else None

    def fetch_facts(self, cik):
        return FACTS

    def recent_filings(self, cik):
        return list(self.filings)

    def earnings_release_text(self, cik, filing):
        return RELEASE


# ---------- fundamentals & valuation basics ----------
def test_fundamentals_changes_margins_cites():
    f = e.fundamentals(FACTS)
    assert round(f["revenue"]["qoq_pct"], 1) == 5.3 and round(f["revenue"]["yoy_pct"], 1) == 25.0
    assert f["revenue"]["source"]["accession"] == "0001-25-000001"
    assert round(f["gross_margin"]["value_pct"], 1) == 45.0 and round(f["gross_margin"]["yoy_pp"], 1) == 5.0
    assert f["debt"]["change_vs_prior_pct"] == -20.0
    assert f["free_cash_flow_annual"]["fcf"] == 150 * M


def test_validation_blocks_bad_data():
    f = e.fundamentals(FACTS)
    assert all(v["status"] == "pass" for v in e.validate(f, FACTS))
    f["gross_profit"]["value"] = 500 * M
    assert any(v["status"] == "fail" for v in e.validate(f, FACTS))


def test_valuation_ordering_and_overrides():
    f = e.fundamentals(FACTS)
    v = e.valuation(FACTS, f, e.scenarios_from(None))
    assert [c["name"] for c in v["cases"]] == ["Bear", "Base", "Bull"]
    bear, base, bull = [c["per_share"] for c in v["cases"]]
    assert bear < base < bull
    v2 = e.valuation(FACTS, f, e.scenarios_from(None, "base growth 12% wacc 8%"))
    assert v2["cases"][1]["per_share"] > base


# ---------- guidance extraction ----------
def test_guidance_quote_and_number_verification():
    g = gd.extract(FakeClient([guide_resp()]), RELEASE)
    assert [x["metric"] for x in g] == ["revenue", "gross_margin"]  # invented EPS quote dropped
    assert g[0]["numbers_verified"] and g[0]["low"] == 100 * M
    g = gd.extract(FakeClient([guide_resp(low=150 * M, high=160 * M)]), RELEASE)
    assert g[0]["low"] is None and not g[0]["numbers_verified"]  # numbers not in the quote are not modeled


def test_focus_keeps_guidance_in_long_text():
    long = "filler " * 10000 + RELEASE + " tail" * 2000
    assert GUIDE_QUOTE in gd.focus(long)


# ---------- bridge ----------
def test_bridge_moves_assumptions_and_respects_locks():
    g = gd.extract(FakeClient([guide_resp()]), RELEASE)
    scs = e.default_scenarios()
    rq, ra = e.quarterly(FACTS, "revenue"), e.annual(FACTS, "revenue")
    br = gd.bridge(scs, g, rq, ra, locked=set())
    m = [b for b in br if b["effect"] == "modeled"][0]
    assert round(m["implied_revenue_growth"], 4) == round(105 / 88 - 1, 4)  # vs same quarter last year
    assert m["compared_to"]["period_end"] == "2024-12-31"
    assert [round(s.growth, 4) for s in scs] == [round(105 / 88 - 1 + d, 4) for d in (-0.04, 0, 0.04)]
    scs = e.default_scenarios()
    gd.bridge(scs, g, rq, ra, locked={"base"})
    assert scs[1].growth == 0.07 and scs[0].growth != 0.02


# ---------- reverse DCF ----------
def test_reverse_dcf_recovers_growth():
    f = e.fundamentals(FACTS)
    v = e.valuation(FACTS, f, e.scenarios_from(None))
    price = v["cases"][1]["per_share"]
    net = -40 * M + 30 * M
    r = e.reverse_dcf(150 * M, price, 1e6, net, 0.09, 0.025)
    assert abs(r["implied_growth"] - 0.07) < 1e-3
    assert e.reverse_dcf(150 * M, 1e9, 1e6, net, 0.09, 0.025)["implied_growth"] is None


# ---------- scorecard ----------
def test_scorecard_grades_and_saves_pending():
    series = {("revenue", "quarter"): e.quarterly(FACTS, "revenue")}
    prior = [{"metric": "revenue", "period_type": "quarter", "low": 96 * M, "high": 98 * M,
              "quote": "Q3 revenue of $96 to $98 million", "target_end": "2025-09-30"},
             {"metric": "revenue", "period_type": "quarter", "low": 96 * M, "high": 99 * M,
              "quote": "Q2 revenue $96-99 million", "target_end": "2025-06-30"}]
    g = gd.extract(FakeClient([guide_resp()]), RELEASE)
    sc = gd.scorecard("ACME", g, series, "2025-09-30", None, prior)
    assert sc["counts"] == {"beat": 1, "met": 0, "missed": 1} and sc["hit_rate"] == 0.5
    assert len(sc["pending"]) == 1 and sc["pending"][0]["target_end"] == "2025-12-30"
    sc2 = gd.scorecard("ACME", g, series, "2025-09-30", None, None)  # persisted, no duplicates
    assert sc2["counts"]["beat"] == 1 and len(sc2["pending"]) == 1


# ---------- end to end ----------
def test_end_to_end_with_release_from_sec():
    d = e.analyze_ticker("ACME", price=3000.0, client=FakeClient([guide_resp()]), sec=FakeSec())
    assert d["guidance"]["source"].startswith("8-K Item 2.02")
    assert d["valuation_after"] and d["valuation_after"]["status"] == "ok"
    b0, b1 = d["valuation"]["cases"][1], d["valuation_after"]["cases"][1]
    assert b1["per_share"] > b0["per_share"]  # guidance implies faster growth than 7% default
    assert d["reverse_dcf"]["implied_growth"] is not None and d["reverse_dcf"]["reading"]
    out = e.render(d)
    for s in ("Valuation bridge", "Reverse DCF", "Guidance scorecard", "Value/share before", "not investment advice"):
        assert s in out, s
    assert "after latest guidance" in d["headline"]


def test_end_to_end_without_key_still_values():
    d = e.analyze_ticker("ACME", client=FakeClient(available=False), sec=FakeSec())
    assert d["valuation"]["status"] == "ok" and d["valuation_after"] is None
    assert "RUNWARE_API_KEY" in d["guidance"]["note"]
    assert "Valuation bridge" not in e.render(d)


# ---------- alerts & chat ----------
def test_alerts_subscribe_and_trigger():
    sec = FakeSec()
    assert "Subscribed" in alerts.subscribe("agent1me", "ACME", sec)
    assert alerts.due(sec) == []  # existing filings don't trigger
    sec.filings.insert(0, {"form": "8-K", "filed": "2026-02-01", "accession": "0001-26-000001", "items": "5.02",
                           "primary_document": "y.htm", "url": "u"})
    assert alerts.due(sec) == []  # non-earnings 8-K ignored
    sec.filings.insert(0, {"form": "10-Q", "filed": "2026-02-02", "accession": "0001-26-000002", "items": "",
                           "primary_document": "z.htm", "url": "u"})
    due = alerts.due(sec)
    assert len(due) == 1 and due[0][2] == ["agent1me"]
    assert alerts.due(sec) == []
    assert alerts.subscriptions_for("agent1me") == ["ACME"]
    assert "Unsubscribed" in alerts.unsubscribe("agent1me", "ACME")


@pytest.fixture
def fake_sec(monkeypatch):
    s = FakeSec()
    monkeypatch.setattr(e, "sec_client", s)
    return s


def test_chat_commands_and_poll(fake_sec):
    assert "Subscribed" in e.handle("subscribe ACME", "agent1x")
    assert "ACME" in e.handle("my alerts", "agent1x")
    out = e.handle("test alert ACME", "agent1x")
    assert out.startswith("EarningsIQ alert (TEST") and "```json" in out
    fake_sec.filings.insert(0, {"form": "10-K", "filed": "2026-03-01", "accession": "0001-26-000003",
                                "items": "", "primary_document": "k.htm", "url": "https://sec/10k"})
    msgs = e.poll()
    assert len(msgs) == 1 and msgs[0][0] == "agent1x" and "new 10-K" in msgs[0][1]
    assert "Reverse DCF" in e.handle("Analyze $ACME price 3000", "agent1x")
    assert e.parse_price("Analyze $ACME at $95.5") == 95.5
    assert "Which company" in e.handle("hello there")
