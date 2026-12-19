from patchbay_policy import map_required, transition


def test_ambiguous_growth_mapping_is_rejected():
    bad = map_required({"growth": 0.08}, ["symbol", "annual_revenue_billions"])
    assert not bad["valid"] and bad["output"] == {}
    assert bad["errors"] == {"symbol": "missing", "annual_revenue_billions": "missing"}
    good = map_required(
        {"ticker": "SYNTH", "annualRevenueBillions": 1},
        ["symbol", "annual_revenue_billions"],
        aliases={"symbol": ["ticker"]},
    )
    assert good["valid"] and good["output"]["symbol"] == "SYNTH"
    assert not map_required({"symbol": None}, ["symbol"])["valid"]


def test_protocol_baseline_change_and_recovery():
    original, event = transition(None, "active", ["p1", "p2"])
    assert event is None
    assert transition(original, "active", ["p2", "p1"])[1] is None
    changed, event = transition(original, "active", ["p3"])
    assert event == "protocol schema changed"
    failed, event = transition(changed, "inactive", ["p3"])
    assert event == "failure"
    assert transition(failed, "active", ["p3"])[1] == "recovery"
