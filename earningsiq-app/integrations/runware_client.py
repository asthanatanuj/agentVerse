"""Shared Runware client for all three agents.

Verified against runware.ai docs on 2026-12-18:
  - Chat: POST {base}/chat/completions (OpenAI format), Bearer auth, model "anthropic:claude@sonnet-5.5",
    text at choices[0].message.content.
  - Speech: taskType "audioInference", model "fishaudio:s3@pro", speech.text / speech.voice,
    result in audioURL (cost returned when includeCost is true).
  - Images: taskType "imageInference" (array of tasks, taskUUID required).

NOT verified (no documented request format found): audio, video and PDF *input* to chat models, and
speech-to-text via API (Whisper/Voxtral are Serverless deploy-your-own). Image input below uses the
OpenAI `image_url` content-part convention and must be tested on your account before you rely on it.
"""
from __future__ import annotations

import hashlib
import json
import uuid

import requests

from shared import config
from shared.usage_tracker import UsageTracker


class RunwareError(RuntimeError):
    pass


class RunwareClient:
    def __init__(self, project: str, api_key: str | None = None, session=None,
                 tracker: UsageTracker | None = None, timeout: int = 90):
        self.project = project
        self.api_key = api_key or config.env("RUNWARE_API_KEY")
        self.session = session or requests
        self.tracker = tracker or UsageTracker()
        self.timeout = timeout
        self._media_cache_path = config.CACHE_DIR / f"media_{project}.json"
        try:
            self._media_cache = json.load(open(self._media_cache_path))
        except (OSError, ValueError):
            self._media_cache = {}

    # ---------- plumbing ----------
    def available(self) -> bool:
        return bool(self.api_key)

    def _post(self, path: str, payload) -> dict | list:
        if not self.api_key:
            raise RunwareError("RUNWARE_API_KEY is not set")
        self.tracker.check(self.project)
        try:
            r = self.session.post(
                f"{config.RUNWARE_BASE_URL}{path}",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=payload, timeout=self.timeout,
            )
        except requests.RequestException as e:
            raise RunwareError(f"network error: {e}") from e
        if r.status_code >= 400:
            raise RunwareError(f"HTTP {r.status_code}: {r.text[:300]}")
        try:
            return r.json()
        except ValueError as e:
            raise RunwareError("non-JSON response") from e

    def _cached(self, key_obj) -> str | None:
        return self._media_cache.get(hashlib.sha256(json.dumps(key_obj, sort_keys=True).encode()).hexdigest())

    def _store(self, key_obj, url: str):
        self._media_cache[hashlib.sha256(json.dumps(key_obj, sort_keys=True).encode()).hexdigest()] = url
        try:
            self._media_cache_path.parent.mkdir(parents=True, exist_ok=True)
            json.dump(self._media_cache, open(self._media_cache_path, "w"))
        except OSError:
            pass

    # ---------- text / multimodal understanding ----------
    def chat(self, system: str, user: str, images: list[str] | None = None, model: str | None = None,
             max_tokens: int = 2048, temperature: float = 0.2) -> str:
        content = user
        if images:  # UNVERIFIED format for Runware; see module docstring
            content = [{"type": "text", "text": user}] + [
                {"type": "image_url", "image_url": {"url": u}} for u in images]
        data = self._post("/chat/completions", {
            "model": model or config.RUNWARE_LLM_MODEL, "max_tokens": max_tokens, "temperature": temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        })
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise RunwareError(f"unexpected chat response shape: {str(data)[:200]}") from e
        usage = data.get("usage") or {}
        self.tracker.record(self.project, "chat", tokens=usage.get("total_tokens"))
        return text

    def chat_json(self, system: str, user: str, images: list[str] | None = None, retries: int = 1) -> dict:
        """Ask for a single JSON object; parse defensively and retry once on malformed output."""
        sys = system + "\nReturn exactly one JSON object and no other text."
        last = ""
        for _ in range(retries + 1):
            last = self.chat(sys, user, images=images)
            s = last.strip()
            a, b = s.find("{"), s.rfind("}")
            if a != -1 and b > a:
                try:
                    v = json.loads(s[a:b + 1])
                    if isinstance(v, dict):
                        return v
                except json.JSONDecodeError:
                    pass
        raise RunwareError(f"model did not return valid JSON: {last[:200]}")

    # ---------- speech ----------
    def tts(self, text: str, voice: str | None = None, model: str | None = None) -> str:
        speech = {"text": text[:9000]}
        if voice:
            speech["voice"] = voice
        key = {"k": "tts", "m": model or config.RUNWARE_TTS_MODEL, "s": speech}
        if (u := self._cached(key)):
            return u
        data = self._post("", [{
            "taskType": "audioInference", "taskUUID": str(uuid.uuid4()),
            "model": model or config.RUNWARE_TTS_MODEL, "speech": speech, "includeCost": True,
        }])
        item = (data.get("data") if isinstance(data, dict) else data)[0]
        url = item.get("audioURL")
        if not url:
            raise RunwareError(f"no audioURL in response: {str(item)[:200]}")
        self.tracker.record(self.project, "tts", cost_usd=item.get("cost"))
        self._store(key, url)
        return url

    # ---------- images ----------
    def image(self, prompt: str, width: int = 1024, height: int = 1024, model: str | None = None) -> str:
        key = {"k": "img", "m": model or config.RUNWARE_IMAGE_MODEL, "p": prompt, "w": width, "h": height}
        if (u := self._cached(key)):
            return u
        data = self._post("", [{
            "taskType": "imageInference", "taskUUID": str(uuid.uuid4()),
            "model": model or config.RUNWARE_IMAGE_MODEL, "positivePrompt": prompt,
            "width": width, "height": height, "outputType": "URL", "includeCost": True,
        }])
        item = (data.get("data") if isinstance(data, dict) else data)[0]
        url = item.get("imageURL")
        if not url:
            raise RunwareError(f"no imageURL in response: {str(item)[:200]}")
        self.tracker.record(self.project, "image", cost_usd=item.get("cost"))
        self._store(key, url)
        return url
