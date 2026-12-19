import pytest

from shared import config


@pytest.fixture(autouse=True)
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    monkeypatch.delenv("RUNWARE_API_KEY", raising=False)


class FakeClient:
    """Stands in for RunwareClient; `responses` is a list of dicts returned by chat_json in order."""

    def __init__(self, responses=None, available=True):
        self.responses, self._avail, self.calls = list(responses or []), available, []

    def available(self):
        return self._avail

    def chat_json(self, system, user, images=None, retries=1):
        self.calls.append(("json", system, user))
        return self.responses.pop(0)

    def chat(self, system, user, **kw):
        self.calls.append(("chat", system, user))
        return "- explanation"

    def tts(self, text, voice=None, model=None):
        return "https://audio.example/x.mp3"

    def image(self, prompt, *a, **k):
        return "https://img.example/x.png"
