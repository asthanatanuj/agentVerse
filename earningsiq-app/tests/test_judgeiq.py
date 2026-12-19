import pytest

from agents.judgeiq import core as j
from tests.conftest import FakeClient

T = ("We built an agent that audits hackathon submissions. Today teams lose eligibility over missing requirements. "
     "Watch this live demo where the agent checks a repository and flags a missing README. "
     "Under the hood it uses uAgents and Runware. We have forty early users and measured a 90 percent catch rate. "
     "Try it on the marketplace today.")


def judge_resp(tech=9, innov=6, use=7, pres=8, ev="live demo where the agent checks a repository"):
    def item(s, e):
        return {"score": s, "evidence": [e] if e else [], "rationale": "r"}
    return {"scores": {"technical": item(tech, ev), "innovation": item(innov, None),
                       "usefulness": item(use, "forty early users"), "presentation": item(pres, "invented quote not in text")},
            "unsupported_claims": ["90 percent catch rate has no evidence"], "missing_demonstrations": ["no failure case"],
            "follow_up_questions": ["How do you handle false positives?"], "improvements": ["Show a real failing audit"],
            "spoken_feedback": "Solid demo."}


def test_weighted_math():
    r = j.normalize_rubric(None)
    assert j.weighted({"technical": 10, "innovation": 10, "usefulness": 10, "presentation": 10}, r) == 100.0
    assert j.weighted({"technical": 10, "innovation": 0, "usefulness": None, "presentation": None}, r) == round(300 / 55 * 10, 1)


def test_validate_caps_and_drops_quotes():
    r = j.normalize_rubric(None)
    v = j.validate_persona(judge_resp(tech=9, pres=10), T, r)
    assert v["scores"]["technical"] == 9.0  # verified evidence keeps high score
    assert v["scores"]["presentation"] == 7.0 and v["details"]["presentation"]["capped_for_missing_evidence"]
    assert v["unverified_quotes_removed"] == 1
    assert v["weighted_score"] == j.weighted(v["scores"], r)


def test_clamp_and_missing_criteria():
    r = j.normalize_rubric(None)
    v = j.validate_persona({"scores": {"technical": {"score": 99, "evidence": ["live demo where the agent checks"]}}}, T, r)
    assert v["scores"]["technical"] == 10.0 and v["scores"]["innovation"] is None


def test_evaluate_panel_and_comparison():
    c = FakeClient([judge_resp(), judge_resp(), judge_resp()])
    r1 = j.evaluate({"transcript": T, "title": "v1"}, "me", client=c)
    assert r1["status"] == "ok" and len(r1["panel"]) == 3 and r1["comparison_to_previous"] is None
    c2 = FakeClient([judge_resp(tech=10, innov=9, use=9, pres=9, ev="forty early users")] * 3)
    r2 = j.evaluate({"transcript": T + " More detail.", "title": "v1"}, "me", client=c2)
    assert r2["comparison_to_previous"]["overall"] > 0
    # innovation 9 had no verified quote, so it was capped at 7: 7 - 6 = +1
    assert r2["comparison_to_previous"]["criteria"]["innovation"] == 1.0
    assert "Panel score" in j.render(r2)


def test_media_opt_in():
    c = FakeClient([judge_resp()] * 3)
    r = j.evaluate({"transcript": T, "spoken": True, "portraits": True}, client=c)
    assert all(x["spoken_audio_url"] and x["portrait_url"] for x in r["panel"])
    r = j.evaluate({"transcript": T}, client=FakeClient([judge_resp()] * 3))
    assert "spoken_audio_url" not in r["panel"][0]


def test_no_key_means_no_fabricated_scores():
    r = j.evaluate({"transcript": T}, client=FakeClient(available=False))
    assert r["status"] == "scoring_unavailable" and "panel" not in r and "no scores are fabricated" in r["note"]


def test_short_transcript_rejected_and_custom_rubric():
    with pytest.raises(ValueError):
        j.evaluate({"transcript": "too short"})
    r = j.normalize_rubric({"criteria": [{"id": "a", "weight": 40}, {"id": "b", "weight": 0}]})
    assert [c["id"] for c in r["criteria"]] == ["a"]
    assert "~40 words" in j.handle("hi", "me")
