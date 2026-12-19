from datetime import datetime, timezone

from agents.submitready import core as s
from tests.conftest import FakeClient

A1 = "agent1q" + "a" * 58
A2 = "agent1q" + "b" * 58
A3 = "agent1q" + "c" * 58
NOW = datetime(2026, 12, 18, 20, 0, tzinfo=timezone.utc)  # noon PST


def getter(repo_status=200, private=False, tree=None, agent_status=200):
    tree = tree if tree is not None else ["README.md", "agents/x.py", ".env.example"]

    def get(url):
        if "/git/trees/" in url:
            return 200, {"tree": [{"path": p} for p in tree]}
        if "api.github.com/repos" in url:
            return repo_status, {"private": private, "default_branch": "main"}
        if "almanac" in url:
            return agent_status, {}
        return None, None
    return get


def by_id(rep, prefix):
    return [c for c in rep["checks"] if c["id"].startswith(prefix)]


def base_req(**kw):
    r = {"repo_url": "https://github.com/o/r", "agent_addresses": [A1, A2, A3], "team_members": ["Me"],
         "purchased_integrations": [{"name": "X", "creator": "Ann", "agent_address": A1},
                                    {"name": "Y", "creator": "Bob", "agent_address": A2},
                                    {"name": "Z", "creator": "Cy", "agent_address": A3}],
         "demo_video_path": "demo.mp4"}
    r.update(kw)
    return r


def run(req, **kw):
    return s.audit(req, client=FakeClient(available=False), get=kw.pop("get", getter()),
                   probe=kw.pop("probe", lambda t: 95.0), now=NOW, **kw)


def test_all_good_has_unknowns_not_eligibility():
    rep = run(base_req())
    assert rep["counts"]["fail"] == 0 and rep["counts"]["unknown"] >= 1  # video limit unconfigured, content unproven
    assert "cannot confirm eligibility" in rep["disclaimer"]
    assert by_id(rep, "video_duration")[0]["status"] == "unknown"


def test_private_or_missing_repo_fails():
    assert by_id(run(base_req(), get=getter(repo_status=404)), "repo_access")[0]["status"] == "fail"
    assert by_id(run(base_req(), get=getter(private=True)), "repo_public")[0]["status"] == "fail"


def test_secret_files_flagged_but_env_example_ok():
    rep = run(base_req(), get=getter(tree=["README.md", ".env"]))
    assert by_id(rep, "repo_secrets")[0]["status"] == "fail"
    assert by_id(run(base_req()), "repo_secrets")[0]["status"] == "pass"


def test_agent_checks():
    rep = run(base_req(agent_addresses=[A1, "agent1bad"]))
    assert by_id(rep, "agent_count")[0]["status"] == "fail"
    assert by_id(rep, "agent_format")[0]["status"] == "fail"
    assert by_id(run(base_req(), get=getter(agent_status=404)), "agent_registered")[0]["status"] == "fail"
    assert by_id(run(base_req(), get=getter(agent_status=500)), "agent_registered")[0]["status"] == "unknown"


def test_integration_rules_conflict_and_own_team():
    two = base_req(purchased_integrations=base_req()["purchased_integrations"][:2])
    assert by_id(run(two), "integration_count")[0]["status"] == "unknown"  # meets 2 not 3
    one = base_req(purchased_integrations=base_req()["purchased_integrations"][:1])
    assert by_id(run(one), "integration_count")[0]["status"] == "fail"
    own = base_req(team_members=["ann"])
    assert by_id(run(own), "integration_not_own")[0]["status"] == "fail"
    dup = base_req(purchased_integrations=[{"name": "a", "creator": "Ann"}, {"name": "b", "creator": "ann"},
                                           {"name": "c", "creator": "Bob"}])
    assert by_id(run(dup), "integration_distinct")[0]["status"] == "fail"


def test_video_duration_limits():
    rules = {**s.load_rules(), "max_video_seconds": 90}
    assert s.check_video(base_req(), rules, lambda t: 95.0).status == "fail"
    assert s.check_video(base_req(), rules, lambda t: 80.0).status == "pass"
    assert s.check_video(base_req(), rules, lambda t: None).status == "unknown"
    assert s.check_video({}, rules).status == "fail"


def test_deadline_passed():
    late = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)
    assert s.check_deadline(s.load_rules(), late).status == "fail"


def test_video_content_requires_verbatim_quote():
    tr = "First we run the earnings agent live. Then the audit agent calls it directly."
    rules = {"required_video_content": ["Working demo", "Marketplace listing"]}
    c = FakeClient([{"items": [{"requirement": "Working demo", "shown": True, "quote": "we run the earnings agent live"},
                               {"requirement": "Marketplace listing", "shown": True, "quote": "see our marketplace page now"}]}])
    res = s.check_video_content({"demo_transcript": tr}, rules, c)
    assert [r.status for r in res] == ["pass", "unknown"] and res[0].kind == "ai-interpreted"


def test_requirement_extraction_drops_unquoted():
    txt = "Teams must submit a demo video under three minutes."
    c = FakeClient([{"requirements": [{"requirement": "video < 3 min", "quote": "submit a demo video under three minutes"},
                                      {"requirement": "invented", "quote": "teams must wear hats"}]}])
    ex = s.extract_requirements(txt, c)
    assert len(ex["items"]) == 1 and "Not official" in ex["note"]


def test_text_request_parsing_and_render():
    req = s.parse_text_request(f"https://github.com/o/r {A1} https://x.com/demo.mp4")
    assert req["repo_url"] == "https://github.com/o/r" and req["agent_addresses"] == [A1]
    assert "SubmitReady audit" in s.render(run(base_req()))
