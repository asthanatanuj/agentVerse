import pytest

from integrations.runware_client import RunwareClient, RunwareError
from shared import config
from shared.usage_tracker import BudgetExceeded, UsageTracker


class Resp:
    def __init__(self, js, code=200):
        self._js, self.status_code, self.text = js, code, str(js)

    def json(self):
        return self._js


class Sess:
    def __init__(self, *resps):
        self.resps, self.posts = list(resps), []

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append((url, headers, json))
        return self.resps.pop(0)


def mk(*resps, project="judgeiq"):
    s = Sess(*resps)
    return RunwareClient(project, api_key="k", session=s), s


def test_chat_shape_and_usage():
    c, s = mk(Resp({"choices": [{"message": {"content": "hi"}}], "usage": {"total_tokens": 42}}))
    assert c.chat("sys", "u") == "hi"
    url, h, body = s.posts[0]
    assert url.endswith("/chat/completions") and h["Authorization"] == "Bearer k"
    assert body["model"] == "anthropic:claude@sonnet-5.5" and body["messages"][0]["role"] == "system"
    assert c.tracker.summary()["judgeiq"]["tokens"] == 42


def test_chat_json_retry_and_failure():
    ok = Resp({"choices": [{"message": {"content": 'noise {"a": 1} tail'}}]})
    bad = Resp({"choices": [{"message": {"content": "not json"}}]})
    c, _ = mk(bad, ok)
    assert c.chat_json("s", "u") == {"a": 1}
    c, _ = mk(bad, bad)
    with pytest.raises(RunwareError):
        c.chat_json("s", "u")


def test_tts_request_cache_and_cost():
    r = Resp({"data": [{"audioURL": "https://a/x.mp3", "cost": 0.002}]})
    c, s = mk(r)
    assert c.tts("hello", voice="v" * 32) == "https://a/x.mp3"
    body = s.posts[0][2][0]
    assert body["taskType"] == "audioInference" and body["model"] == "fishaudio:s3@pro"
    assert body["speech"] == {"text": "hello", "voice": "v" * 32} and body["taskUUID"]
    assert c.tts("hello", voice="v" * 32) == "https://a/x.mp3" and len(s.posts) == 1  # cached
    assert abs(c.tracker.summary()["judgeiq"]["cost_usd"] - 0.002) < 1e-9


def test_http_error_and_missing_key():
    c, _ = mk(Resp({"error": "x"}, 401))
    with pytest.raises(RunwareError):
        c.chat("s", "u")
    with pytest.raises(RunwareError):
        RunwareClient("judgeiq", api_key=None, session=Sess()).chat("s", "u")


def test_budget_cap(monkeypatch):
    monkeypatch.setitem(config.BUDGET_USD, "judgeiq", 0.01)
    t = UsageTracker()
    t.record("judgeiq", "tts", cost_usd=0.02)
    with pytest.raises(BudgetExceeded):
        t.check("judgeiq")
