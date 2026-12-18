import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

import judge
import ledger
from judge import GenerateExampleRequest, Pitch, evaluate, generate
from ledger import Blocked
from scoring import DEFAULT, MODEL, Review, Rubric, aggregate, compare, measure

TEXT = "Students waste hours. We built a demo."
TASK = {"model": MODEL, "taskType": "textInference"}


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    judge.sessions.clear()
    monkeypatch.setattr(ledger, "DB", tmp_path / "usage.sqlite")
    for k, v in {
        "JUDGEIQ_PRODUCTION": "0",
        "JUDGEIQ_LIVE_TESTS": "0",
        "JUDGEIQ_MAX_ATTEMPTS": "3",
        "RUNWARE_API_KEY": "test-secret",
        "JUDGEIQ_REQUEST_LIMIT_USD": "0.63",
        "JUDGEIQ_PRICES_VERIFIED": "1",
        "JUDGEIQ_PRIOR_SPEND_USD": "0",
        "JUDGEIQ_PUBLIC_VOICE_ID": "a" * 32,
    }.items():
        monkeypatch.setenv(k, v)
    # Even a regression in billing configuration cannot reach the network.
    monkeypatch.setattr(
        httpx.AsyncClient, "send", AsyncMock(side_effect=AssertionError("No network"))
    )


@pytest.fixture
def active(monkeypatch):
    monkeypatch.setenv("JUDGEIQ_LIVE_TESTS", "1")


def review(score=75):
    return {
        "transcript": TEXT,
        "criteria": [
            {
                "id": c["id"],
                "score": score,
                "status": "assessed",
                "evidence": ["Students"],
                "feedback": "Quantify the delay.",
            }
            for c in DEFAULT
        ],
        "strengths": ["Specific user."],
        "improvements": ["Show a demo."],
        "follow_up_questions": ["Who pays?"],
        "improved_script": "We built a demo. Students waste hours.",
        "confirm": ["Verify duration."],
    }


def result(score=75, seconds=None):
    return aggregate(
        Review(**review(score)), Rubric(criteria=DEFAULT), TEXT, seconds, MODEL
    )


def test_weighted():
    r = review()
    r["criteria"][0]["score"] = 0
    data = aggregate(Review(**r), Rubric(criteria=DEFAULT), TEXT, None, MODEL)
    assert data["overall_score"] == 54 and data["assessed_weight_pct"] == 90
    assert data["provisional"] and data["criteria"][4]["score"] is None
    assert data["delivery"]["wpm"] is data["delivery"]["filler_count"] is None
    assert measure("um like uh erm summer", 30)["filler_count"] == 3
    assert measure("one two three", 30)["wpm"] == 6


def test_unsupported_evidence():
    r = review()
    for m in r["criteria"]:
        m["evidence"] = ["invented"]
    data = aggregate(Review(**r), Rubric(criteria=DEFAULT), TEXT, 10, MODEL)
    assert data["overall_score"] is None and data["assessed_weight_pct"] == 0
    assert (
        all(not m["evidence"] for m in data["criteria"])
        and "unsupported" in data["warnings"][-1]
    )


@pytest.mark.parametrize("bad", [-1, 101, True, 1.5, "42", None])
def test_invalid_marks(bad):
    with pytest.raises(ValueError):
        Review(**review(bad))


def test_bad_ids_and_rewrite():
    r = review()
    r["criteria"][0]["id"] = "unknown"
    with pytest.raises(ValueError):
        aggregate(Review(**r), Rubric(criteria=DEFAULT), TEXT, None, MODEL)
    r = review()
    r["improved_script"] = "Revenue rose 30%."
    with pytest.raises(ValueError):
        aggregate(Review(**r), Rubric(criteria=DEFAULT), TEXT, None, MODEL)


@pytest.mark.parametrize("delta", [-11, 0, 11])
def test_comparison(delta):
    old = result()
    new = result(75 + delta)
    diff = compare(old, new)
    assert diff["delta"] == delta and set(diff["changes"].values()) == {delta}
    for field in (
        "modality",
        "model_version",
        "prompt_version",
        "rubric",
        "rubric_version",
    ):
        assert compare(old, {**new, field: "changed"}) is None
    new["criteria"][0]["score"] = None
    assert compare(old, new) is None


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"audio": "http://127.0.0.1/a"},
        {"audio": "https://key@site.org/a"},
        {"audio": "data:audio/wav;base64,!!!!"},
        {"audio": "data:audio/wav;base64," + "a" * 13_333_337},
        {"text": "test", "video": "bad"},
        {"text": "a" * 16001},
        {"text": TEXT, "rubric": []},
        {"text": TEXT, "rubric": [DEFAULT[0]]},
        {"text": TEXT, "rubric": [DEFAULT[0]] * 4},
    ],
    ids=[str(i) for i in range(10)],
)
def test_invalid(args):
    assert asyncio.run(evaluate(Pitch(**args))).error


def test_limits_and_deletion():
    req = Pitch(text=TEXT)

    async def exercise():
        for i in range(3):
            req.text = str(i)
            assert not (await evaluate(req)).error
        req.text = "4"
        assert "limit" in (await evaluate(req)).error
        req.target_seconds = 90
        assert "locked" in (await evaluate(req)).error
        judge.delete("local", req.session_id)
        assert not judge.sessions

    asyncio.run(exercise())


def test_dispatch_and_cache(active, monkeypatch):
    calls = []

    async def send(self, request, **kwargs):
        body = json.loads(request.content)[0]
        calls.append(body)
        assert (
            body["includeCost"]
            and request.headers["Authorization"] == "Bearer test-secret"
        )
        payload = {"taskUUID": body["taskUUID"], "cost": 0.0001}
        if body["taskType"] == "textInference":
            assert body["outputFormat"] == "JSON" and body["includeUsage"]
            assert body["inputs"]["audios"][0].startswith("data:audio/mpeg")
            payload["text"] = json.dumps(review())
        else:
            payload["audioBase64Data"] = "YWJj"
        return httpx.Response(200, request=request, json={"data": [payload]})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(judge.media, "decode", lambda uri: b"a" * 64000)
    monkeypatch.setattr(judge.media, "mp3", lambda *a: b"mp3")

    async def exercise():
        req = Pitch(audio="mock")
        a, b = await asyncio.gather(evaluate(req), evaluate(req))
        assert a.attempt_id == b.attempt_id and a.total == 75
        assert a.result["coaching"]["criterion_id"] == "technical"
        assert a.result["coaching"] == b.result["coaching"]
        assert (
            a.result["transcript"] == TEXT
            and a.result["improved_script"] == review()["improved_script"]
        )
        assert a.result["delivery"]["duration_seconds"] == 2
        speech = GenerateExampleRequest(
            session_id=req.session_id, attempt_id=a.attempt_id
        )
        x, y = await asyncio.gather(generate(speech), generate(speech))
        assert x.audio == y.audio and x.audio.endswith("YWJj")
        assert (await generate(speech, "other")).error
        judge.delete("local", req.session_id)
        assert (await generate(speech)).error
        assert len(calls) == 2 and "secret" not in a.model_dump_json()

    asyncio.run(exercise())


def test_pending_timeout(active, monkeypatch):
    send = AsyncMock(side_effect=httpx.ReadTimeout("test-secret"))
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    req = Pitch(text=TEXT)
    for _ in range(2):
        r = asyncio.run(evaluate(req))
        assert r.error and "secret" not in r.error
    assert send.await_count == 1
    with pytest.raises(Blocked):
        ledger.reserve("another", TASK)


@pytest.mark.parametrize("case", ["invalid", "mismatch", "missing", "rate", "empty"])
def test_provider_errors(case, active, monkeypatch):
    async def send(self, request, **kwargs):
        uid = json.loads(request.content)[0]["taskUUID"]
        row = {
            "taskUUID": "wrong" if case == "mismatch" else uid,
            "text": "invalid",
            "cost": 0.01,
        }
        if case == "missing":
            del row["cost"]
        return httpx.Response(
            429 if case == "rate" else 200,
            request=request,
            json={"data": [] if case == "empty" else [row]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    assert asyncio.run(evaluate(Pitch(text=TEXT))).error
    if case != "invalid":
        with pytest.raises(Blocked):
            ledger.reserve("next", TASK)


def test_poll(active, monkeypatch):
    tasks = []

    async def send(self, request, **kwargs):
        body = json.loads(request.content)[0]
        tasks.append(body)
        row = (
            {"taskUUID": body["taskUUID"], "status": "processing"}
            if len(tasks) == 1
            else {
                "taskUUID": body["taskUUID"],
                "cost": 0.001,
                "text": json.dumps(review()),
            }
        )
        return httpx.Response(200, request=request, json={"data": [row]})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    assert asyncio.run(evaluate(Pitch(text=TEXT))).total == 75
    assert tasks[1] == {"taskType": "getResponse", "taskUUID": tasks[0]["taskUUID"]}


def test_budget_concurrency(active):
    def reserve(i):
        try:
            return ledger.reserve(str(i), TASK)
        except Blocked:
            return None

    with ThreadPoolExecutor(8) as pool:
        ids = list(filter(None, pool.map(reserve, range(8))))
    assert len(ids) == 1
    ledger.settle(ids[0], 0.5)
    with pytest.raises(Blocked):
        ledger.reserve("next", TASK)


@pytest.mark.parametrize("prior", ["", "-1", "NaN", "19.99", "20", "21"])
def test_prior(active, monkeypatch, prior):
    monkeypatch.setenv("JUDGEIQ_PRIOR_SPEND_USD", prior)
    with pytest.raises(Blocked):
        ledger.reserve("one", TASK)


def test_guards(monkeypatch):
    with pytest.raises(Blocked):
        ledger.reserve("one", TASK)
    monkeypatch.setenv("JUDGEIQ_LIVE_TESTS", "1")
    with pytest.raises(Blocked):
        ledger.reserve("one", {**TASK, "model": "other"})
    monkeypatch.setenv("JUDGEIQ_REQUEST_LIMIT_USD", "0.1")
    with pytest.raises(Blocked):
        ledger.reserve("one", TASK)
    monkeypatch.setenv("JUDGEIQ_REQUEST_LIMIT_USD", "0.63")
    monkeypatch.setattr(ledger, "DB", ledger.DB.parent)
    with pytest.raises(Blocked):
        ledger.reserve("one", TASK)


def test_protocol():
    from agent import ChatAcknowledgement, ChatMessage, TextContent, receive, score

    ctx = AsyncMock()
    ctx.session = uuid4()
    msg = ChatMessage(content=[TextContent(text=TEXT)])
    asyncio.run(receive(ctx, "agent", msg))
    ack, response = [call.args[1] for call in ctx.send.await_args_list]
    assert (
        isinstance(ack, ChatAcknowledgement) and ack.acknowledged_msg_id == msg.msg_id
    )
    assert "simulated" in response.text()
    for req in [Pitch(), Pitch(text=TEXT)]:
        asyncio.run(score(ctx, "agent", req))
        reply = ctx.send.await_args.args[1]
        assert reply.request_id == req.request_id and bool(reply.error) == (
            not req.text
        )


def test_recovery_only_polls_original(active, monkeypatch):
    from reconcile import recover

    uid = ledger.reserve("first", TASK)
    with pytest.raises(Blocked):
        ledger.settle(uid, None)

    async def send(self, request, **kwargs):
        assert json.loads(request.content) == [
            {"taskType": "getResponse", "taskUUID": uid}
        ]
        return httpx.Response(
            200,
            request=request,
            json={"data": [{"taskUUID": uid, "status": "success", "cost": 0.001}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    asyncio.run(recover(uid))
    with pytest.raises(Blocked):
        ledger.reserve("first", TASK)
    assert ledger.reserve("different", TASK) != uid


def test_browser_api_isolation(active, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    import runware
    from webapp import create_app

    provider = AsyncMock(
        side_effect=[{"text": json.dumps(review())}, Blocked("Speech unavailable")]
    )
    monkeypatch.setattr(runware, "dispatch", provider)

    async def exercise():
        async with TestClient(TestServer(create_app())) as client:

            async def post(path, sid, **args):
                async with client.post(
                    "/" + path, json=args, headers={"X-JudgeIQ": sid}
                ) as response:
                    return await response.json()

            sid = str(uuid4())
            assert not (await post("history", sid))["attempts"]
            assert provider.await_count == 0
            result = await post("evaluate", sid, text=TEXT)
            assert result["result"]["improved_script"] == review()["improved_script"]
            assert "test-secret" not in json.dumps(result)
            second = str(uuid4())
            assert not (await post("history", second))["attempts"]
            assert (
                await post("example-audio", second, attempt_id=result["attempt_id"])
            )["error"]
            assert (await post("example-audio", sid, attempt_id=result["attempt_id"]))[
                "error"
            ]
            assert (await post("history", sid))["attempts"][0]["transcript"] == TEXT
            await post("delete", sid)
            assert not (await post("history", sid))["attempts"]
            assert provider.await_count == 2

    asyncio.run(exercise())


def test_missing_cost_lock(active):
    uid = ledger.reserve("request", TASK)
    with pytest.raises(Blocked):
        ledger.settle(uid, None)
    with ledger.transaction() as db:
        assert db.execute("SELECT reserved,actual,status FROM tasks").fetchone() == (
            622592000,
            None,
            "unknown",
        )
    with pytest.raises(Blocked):
        ledger.reserve("different", TASK)


def test_prior_cannot_reset(active, monkeypatch):
    monkeypatch.setenv("JUDGEIQ_PRIOR_SPEND_USD", "19.35")
    ledger.settle(ledger.reserve("one", TASK), 0.05)
    with pytest.raises(Blocked):
        ledger.reserve("two", TASK)
    monkeypatch.setenv("JUDGEIQ_PRIOR_SPEND_USD", "0")
    with pytest.raises(Blocked):
        ledger.reserve("three", TASK)


def test_voice_reservation_covers_provider_rounding(active):
    from runware import speech_task

    task = speech_task("x" * 353, "a" * 32)
    assert ledger.bound(task) == 5666000
    ledger.settle(ledger.reserve("rounded-speech", task), "0.005666")
    assert ledger.reserve("subsequent-analysis", TASK)


def test_live_captions_use_only_local_whisper(active, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    from webapp import MAX_PREVIEW_BYTES, create_app

    calls = []

    def local_preview(pcm, *, preview):
        calls.append((pcm, preview))
        return "Live words"

    monkeypatch.setattr(judge.media, "transcribe", local_preview)

    async def exercise():
        async with TestClient(TestServer(create_app())) as client:
            headers = {"X-JudgeIQ": str(uuid4())}
            clip = bytes(MAX_PREVIEW_BYTES)
            async with client.post("/caption", data=clip, headers=headers) as response:
                assert await response.json() == {"text": "Live words"}
            for invalid in (b"x", clip + b"xx"):
                async with client.post(
                    "/caption", data=invalid, headers=headers
                ) as response:
                    assert response.status == 400
            async with client.post("/caption", data=clip) as response:
                assert response.status == 400

    asyncio.run(exercise())
    assert len(calls) == 1 and calls[0][1] and len(calls[0][0]) == MAX_PREVIEW_BYTES
    assert not ledger.DB.exists()


def test_hosted_pool_is_counted_locally(active):
    uid = ledger.reserve("local", TASK)
    ledger.settle(uid, ".02")
    ledger.reserve_hosted("hosted", ledger.amount("1"), ledger.amount(".70"))
    with pytest.raises(Blocked, match="remaining"):
        ledger.reserve("local-with-hold", TASK)
    ledger.settle_hosted_development("hosted", ledger.amount(".003"))
    assert ledger.reserve("local-after-hosted-test", TASK)
    with ledger.transaction() as db:
        assert ledger.hosted_totals(db) == (ledger.amount("1"), ledger.amount(".003"))


def test_hosted_budget_survives_requests(monkeypatch):
    from hosted_agent import hosted_ledger

    class Storage(dict):
        def set(self, key, value):
            self[key] = value

    monkeypatch.setenv("JUDGEIQ_HOSTED_ALLOCATION_ID", "hosted")
    storage = Storage(
        judgeiq_budget_v1=json.dumps(
            {"version": 1, "scope": "test", "allocation": "hosted", "tasks": {}}
        )
    )
    token = hosted_ledger.active_storage.set(storage)
    try:
        uid = hosted_ledger.reserve("first", TASK)
        with pytest.raises(Blocked, match="unresolved"):
            hosted_ledger.reserve("second", TASK)
        hosted_ledger.settle(uid, ".10")
        with pytest.raises(Blocked, match="exhausted"):
            hosted_ledger.reserve("second", TASK)
        assert (
            json.loads(storage["judgeiq_budget_v1"])["tasks"]["first"]["status"]
            == "settled"
        )
    finally:
        hosted_ledger.active_storage.reset(token)


def coaching_attempt(identifier, technical=35, **overrides):
    raw = review(75)
    for item in raw["criteria"]:
        item["score"] = {"technical": technical, **overrides}.get(item["id"], 75)
    outcome = aggregate(Review(**raw), Rubric(criteria=DEFAULT), TEXT, 30, MODEL)
    outcome["attempt_id"] = identifier
    return outcome


@pytest.mark.parametrize(
    "technical, focus, message",
    [
        (80, "clarity", "rose 45 points"),
        (35, "technical", "unchanged"),
        (32, "technical", "fell 3 points"),
        (38, "technical", "below the 5-point threshold"),
    ],
)
def test_coaching_adapts_to_comparable_criterion_changes(technical, focus, message):
    from coaching import choose_next_action

    first = coaching_attempt("first", clarity=55, delivery=10)
    first["coaching"] = choose_next_action(first, remaining=2)
    assert (
        first["coaching"]["criterion_id"] == "technical"
    )  # weighted gap beats raw delivery score
    second = coaching_attempt("second", technical, clarity=55, delivery=10)
    second["comparison"] = compare(first, second)
    plan = choose_next_action(second, first, remaining=1)
    assert plan["criterion_id"] == focus and message in plan["reason"]
    assert plan["change"]["changes"]["technical"] == technical - 35
    assert plan["exercise"] != first["coaching"]["exercise"]
    assert plan["attempts_remaining"] == 1 and plan["baseline"] == "first"


def test_coaching_respects_missing_evidence_new_baselines_and_goal():
    from coaching import choose_next_action

    high = coaching_attempt(
        "high", 99, clarity=99, innovation=99, persuasion=99, delivery=99, coverage=99
    )
    assert choose_next_action(high)["status"] == "goal_met"
    text = result(99)
    text.update(attempt_id="text", comparison=compare(high, text))
    missing = choose_next_action(text, high, remaining=1)
    assert (
        missing["action"] == "request_input" and missing["criterion_id"] == "delivery"
    )
    assert missing["baseline"] == "text" and missing["change"] is None
    assert "separate baseline" in missing["reason"]
    changed = {**high, "attempt_id": "new", "model_version": "newer"}
    assert compare(high, changed) is None
    assert compare(high, {**high, "rubric": {"criteria": []}}) is None
    withheld = {
        **high,
        "criteria": [{**mark, "evidence": []} for mark in high["criteria"]],
    }
    assert choose_next_action(withheld)["action"] == "request_input"
    assert (
        choose_next_action(coaching_attempt("low"), remaining=0)["status"] == "blocked"
    )


def test_coaching_controls_and_history_do_not_evaluate(active, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    from webapp import create_app

    dispatch = AsyncMock(return_value={"text": json.dumps(review())})
    monkeypatch.setattr(judge.runware, "dispatch", dispatch)

    async def exercise():
        async with TestClient(TestServer(create_app())) as client:
            owner = str(uuid4())

            async def post(path, body, sid=owner):
                response = await client.post(
                    path, json=body, headers={"X-JudgeIQ": sid}
                )
                return await response.json()

            assert (await post("/coach", {"goal": 90, "paused": True}))[
                "status"
            ] == "paused"
            assert (
                "Resume coaching" in (await post("/evaluate", {"text": TEXT}))["error"]
            )
            assert dispatch.await_count == 0
            assert (await post("/coach", {"paused": False}))[
                "status"
            ] == "awaiting_recording"
            first = await post("/evaluate", {"text": TEXT})
            again = await post("/evaluate", {"text": TEXT})
            assert (
                again["attempt_id"] == first["attempt_id"] and dispatch.await_count == 1
            )
            assert (await post("/history", {}))["coaching"]["goal"]["target"] == 90
            assert (await post("/history", {}, str(uuid4())))["coaching"][
                "latest_attempt"
            ] is None
            assert dispatch.await_count == 1

    asyncio.run(exercise())
