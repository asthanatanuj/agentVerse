import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from judge import RUBRIC, Pitch, evaluate


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("RUNWARE_API_KEY", raising=False)


def run(**kwargs):
    return asyncio.run(evaluate(Pitch(**kwargs)))


def test_local():
    result = run(text="Teams waste hours.", spoken=True)
    assert result.total == 20 and result.warning and result.mode.startswith("Local")
    assert result.scores.keys() == RUBRIC.keys()


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"text": " " * 5},
        {"text": "a" * 16001},
        {"video": "file:///tmp/demo"},
        {"audio": "data:audio/wav;base64,!"},
        {"video": "https://example.org/demo", "audio": "https://example.org/demo"},
    ],
)
def test_invalid(args):
    assert run(**args).error


def test_media_requires_key():
    assert "key missing" in run(audio="https://example.org/file.mp3").error


@pytest.fixture
def online(monkeypatch):
    monkeypatch.setenv("RUNWARE_API_KEY", "private-test")
    mock = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "post", mock)
    return mock


def response(data, status=200):
    return httpx.Response(
        status,
        json={"data": [data]},
        request=httpx.Request("POST", "https://api.runware.ai/v1"),
    )


def review():
    return {
        "marks": {key: {"score": 13, "reason": "Some evidence"} for key in RUBRIC},
        "feedback": "Show usage.",
        "question": "How many users?",
    }


@pytest.mark.parametrize(
    "kind,value",
    [
        ("audio", "data:audio/wav;base64,YQ=="),
        ("video", "https://example.org/demo.mp4"),
    ],
)
def test_pipeline(online, kind, value):
    online.side_effect = [
        response({"text": json.dumps(review())}),
        response({"audioURL": "https://example.org/result.mp3"}),
    ]
    result = run(**{kind: value}, spoken=True)
    assert result.total == 65 and result.audio_url.endswith(".mp3")
    text, speech = [call.kwargs["json"][0] for call in online.call_args_list]
    assert text["inputs"] == {kind + "s": [value]}
    assert text["model"] == "google:gemini@3-flash"
    assert "65 out of 100" in speech["speech"]["text"]
    assert speech["model"] == "fishaudio:s2.1@pro"


@pytest.mark.parametrize("score", [-1, 21, True, 2.5, "20"])
def test_bad_score(online, score):
    data = review()
    data["marks"]["problem"]["score"] = score
    online.return_value = response({"text": json.dumps(data)})
    assert run(text="pitch").error


def test_poll_and_speech_failure(online, monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    online.side_effect = [
        response({"status": "processing"}),
        response({"text": json.dumps(review())}),
        response({}, 401),
    ]
    result = run(text="pitch", spoken=True)
    assert (
        result.total == 65
        and "401" in result.warning
        and "private-test" not in result.warning
    )
    first, poll, _ = [call.kwargs["json"][0] for call in online.call_args_list]
    assert poll == {"taskType": "getResponse", "taskUUID": first["taskUUID"]}


def test_failure(online):
    online.side_effect = httpx.ReadTimeout("private-test")
    assert run(text="pitch").error == "Runware timed out."


def test_chat(monkeypatch):
    from agent import ChatAcknowledgement, ChatMessage, TextContent, receive

    ctx = AsyncMock()
    message = ChatMessage(content=[TextContent(text="Teams waste hours.")])
    asyncio.run(receive(ctx, "sender", message))
    ack, reply = [call.args[1] for call in ctx.send.await_args_list]
    assert (
        isinstance(ack, ChatAcknowledgement)
        and ack.acknowledged_msg_id == message.msg_id
    )
    assert "20/100" in reply.text()
