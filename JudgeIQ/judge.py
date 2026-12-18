"""Shared service for Fetch.ai and the browser. Session data never enters the spend DB."""

import asyncio
import base64
import hashlib
import json
import os
import time
from collections import deque
from dataclasses import dataclass, field
from uuid import uuid4

from pydantic.v1 import Field
from uagents import Model

import ledger
import media
import runware
from coaching import DEFAULT_TARGET, choose_next_action
from ledger import Blocked
from offline import checklist
from scoring import (
    DEFAULT,
    MODEL,
    VERSION,
    VOICE_MODEL,
    Review,
    Rubric,
    aggregate,
    compare,
)


def new_id():
    return str(uuid4())


class Pitch(Model):
    request_id: str = Field(default_factory=new_id)
    session_id: str = Field(default_factory=new_id)
    text: str = ""
    audio: str = ""
    video: str = ""
    rubric: list[dict] | None = None
    target_seconds: int = 180


class Verdict(Model):
    request_id: str = ""
    session_id: str = ""
    attempt_id: str = ""
    mode: str = ""
    total: int | None = None
    scores: dict[str, int | None] = Field(default_factory=dict)
    feedback: str = ""
    result: dict = Field(default_factory=dict)
    error: str = ""


class GenerateExampleRequest(Model):
    request_id: str = Field(default_factory=new_id)
    session_id: str
    attempt_id: str
    kind: str = "example"


class GenerateExampleResponse(Model):
    request_id: str
    audio: str = ""
    error: str = ""


def digest(*values):
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


@dataclass
class Session:
    config: str = ""
    goal: int = DEFAULT_TARGET
    paused: bool = False
    attempts: dict = field(default_factory=dict)
    audio: dict = field(default_factory=dict)
    times: deque = field(default_factory=deque)
    updated: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def throttle(self):
        now = time.monotonic()
        while self.times and now - self.times[0] >= 60:
            self.times.popleft()
        if len(self.times) >= 8:
            raise Blocked("Please wait a minute before requesting more work.")
        self.times.append(now)


sessions = {}


def purge():
    for key, s in list(sessions.items()):
        if not s.lock.locked() and time.monotonic() - s.updated > 1800:
            del sessions[key]


def find(owner, sid, create=False):
    purge()
    key = (owner, sid)
    if key not in sessions:
        if not create or len(sessions) >= 64:
            raise Blocked("Session unavailable or expired.")
        sessions[key] = Session()
    return sessions[key]


def delete(owner, sid):
    session = sessions.get((owner, sid))
    if session and session.lock.locked():
        raise Blocked("Wait for processing to finish.")
    sessions.pop((owner, sid), None)


def limit():
    return max(1, min(int(os.getenv("JUDGEIQ_MAX_ATTEMPTS", "3")), 10))


def coaching_view(session=None):
    if session is None:
        return choose_next_action(remaining=limit())
    attempts = list(session.attempts.values())
    latest = attempts[-1] if attempts else None
    previous = attempts[-2] if len(attempts) > 1 else None
    saved = latest.get("coaching") if latest else None
    if saved and saved["goal"]["target"] == session.goal:
        plan = saved.copy()
    else:
        plan = choose_next_action(
            latest, previous, target=session.goal, remaining=limit() - len(attempts)
        )
    if session.paused:
        plan.update(
            status="paused",
            action="resume",
            reason="Practice is paused. Resume when you are ready.",
        )
    return plan


async def update_coaching(owner, sid, changes):
    target = changes.get("goal")
    paused = changes.get("paused")
    if "goal" in changes and (type(target) is not int or not 1 <= target <= 100):
        raise Blocked("Set a target score from 1 to 100.")
    if "paused" in changes and type(paused) is not bool:
        raise Blocked("Invalid coaching pause state.")
    session = find(owner, sid, True)
    async with session.lock:
        if target is not None:
            session.goal = target
        if paused is not None:
            session.paused = paused
        session.updated = time.monotonic()
        return coaching_view(session)


def validate_ids(req):
    from uuid import UUID

    for value in (req.session_id, req.request_id):
        if str(UUID(value)) != value:
            raise Blocked("Invalid session or request UUID.")


async def analyze(pitch, owner):
    validate_ids(pitch)
    text = pitch.text.strip()
    if pitch.video or bool(text) == bool(pitch.audio) or len(text) > 16000:
        raise Blocked(
            "Send one audio clip or a transcript up to 16,000 characters. Video is disabled."
        )
    try:
        rubric = Rubric(
            criteria=DEFAULT if pitch.rubric is None else pitch.rubric,
            target_seconds=pitch.target_seconds,
        )
    except ValueError:
        raise Blocked(
            "Invalid rubric. Use unique IDs, positive integer weights totaling 100 and a 10–180 second target."
        ) from None
    online = ledger.mode() != "offline"
    model = MODEL if online else "offline-checklist-v2"
    config = digest(rubric.model_dump(), model, VERSION)
    session = find(owner, pitch.session_id, True)
    async with session.lock:
        if session.config and session.config != config:
            raise Blocked(
                "The rubric and model are locked. Start a new session to change them."
            )
        session.throttle()
        pcm = (
            await asyncio.to_thread(media.decode, pitch.audio) if pitch.audio else None
        )
        seconds = len(pcm) / 32000 if pcm else None
        key = digest(
            owner,
            pitch.session_id,
            config,
            "audio" if pcm else "text",
            hashlib.sha256(pcm or text.encode()).hexdigest(),
        )
        if key in session.attempts:
            return session.attempts[key]
        if session.paused:
            raise Blocked("Resume coaching before submitting a new attempt.")
        if len(session.attempts) >= limit():
            raise Blocked("Session attempt limit reached.")
        if online:
            audio = None
            if pcm:
                mime, encoded = await asyncio.to_thread(media.encode_for_provider, pcm)
                audio = f"data:{mime};base64," + base64.b64encode(encoded).decode()
            response = await runware.dispatch(
                runware.analysis_task(rubric, text, audio), key
            )
            review = Review.model_validate_json(response["text"])
        else:
            transcript = await asyncio.to_thread(media.transcribe, pcm) if pcm else text
            review = checklist(transcript, rubric, seconds)
        data = aggregate(review, rubric, text, seconds, model)
        previous = list(session.attempts.values())
        data.update(
            attempt_id=new_id(),
            request_id=pitch.request_id,
            mode="Runware" if online else "Offline checklist estimate",
            comparison=compare(previous[-1], data) if previous else None,
        )
        data["coaching"] = choose_next_action(
            data,
            previous[-1] if previous else None,
            target=session.goal,
            remaining=limit() - len(previous) - 1,
        )
        session.config = config
        session.attempts[key] = data
        session.updated = time.monotonic()
        return data


async def evaluate(pitch, owner="local"):
    try:
        r = await analyze(pitch, owner)
        return Verdict(
            request_id=pitch.request_id,
            session_id=pitch.session_id,
            attempt_id=r["attempt_id"],
            mode=r["mode"],
            total=r["overall_score"],
            scores={m["id"]: m["score"] for m in r["criteria"]},
            feedback=" ".join(r["improvements"]),
            result={**r, "request_id": pitch.request_id},
        )
    except Blocked as exc:
        error = str(exc)
    except (ValueError, KeyError, TypeError, RecursionError):
        error = "Invalid input or model result. Check IDs, recording, evidence and script limits."
    return Verdict(
        request_id=pitch.request_id[:64], session_id=pitch.session_id[:64], error=error
    )


async def generate(req, owner="local"):
    try:
        validate_ids(req)
        session = find(owner, req.session_id)
        async with session.lock:
            attempt = next(
                (
                    r
                    for r in session.attempts.values()
                    if r["attempt_id"] == req.attempt_id
                ),
                None,
            )
            if not attempt or req.kind not in ("example", "comment"):
                raise Blocked("Unknown attempt or narration type.")
            script = (
                attempt["improved_script"]
                if req.kind == "example"
                else attempt["improvements"][0].encode()[:600].decode(errors="ignore")
            )
            online = ledger.mode() != "offline"
            if online != (attempt["model_version"] == MODEL):
                raise Blocked("Billing mode changed. Start another session.")
            voice = os.getenv("JUDGEIQ_PUBLIC_VOICE_ID", "") if online else "macOS"
            key = digest(
                owner, req.session_id, script, voice, VOICE_MODEL if online else "say"
            )
            if key not in session.audio:
                session.throttle()
                if online:
                    result = await runware.dispatch(
                        runware.speech_task(script, voice), key
                    )
                    data = base64.b64decode(result["audioBase64Data"], validate=True)
                else:
                    data = await asyncio.to_thread(media.local_speech, script)
                if not data or len(data) > 10_000_000:
                    raise Blocked("Invalid narration.")
                session.audio[key] = (
                    "data:audio/mpeg;base64," + base64.b64encode(data).decode()
                )
            session.updated = time.monotonic()
            return GenerateExampleResponse(
                request_id=req.request_id, audio=session.audio[key]
            )
    except Blocked as exc:
        message = str(exc)
    except (ValueError, KeyError, TypeError, RecursionError):
        message = "Invalid narration response or request."
    return GenerateExampleResponse(request_id=req.request_id[:64], error=message)
