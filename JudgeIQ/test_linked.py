import asyncio
from unittest.mock import AsyncMock

import judge
from aiohttp.test_utils import TestClient, TestServer
from linked_web import create_app

from agentiq import unified

ORIGIN = "https://judgeiq.example"
SECRET = "local-test-only-" * 4
HEADERS = {"Host": "judgeiq.example", "Origin": ORIGIN}


def test_private_practice_persists_and_results_do_not_evaluate(tmp_path, monkeypatch):
    monkeypatch.setenv("JUDGEIQ_LIVE_TESTS", "0")
    monkeypatch.setenv("JUDGEIQ_PRODUCTION", "0")
    build = lambda: create_app(ORIGIN, SECRET, tmp_path / "results.sqlite")
    infer = AsyncMock(side_effect=AssertionError("Offline test only"))
    monkeypatch.setattr(judge.runware, "dispatch", infer)

    async def exercise():
        agent = {"Host": "judgeiq.example", "Authorization": "Bearer " + SECRET}
        async with TestClient(TestServer(build())) as web:

            async def post(path, payload, headers=HEADERS):
                async with web.post(path, headers=headers, json=payload) as response:
                    return response.status, await response.json(), response.cookies

            assert (await post("/bridge/create", {"owner": "test-owner"}))[0] == 403
            _, grant, _ = await post("/bridge/create", {"owner": "test-owner"}, agent)
            token = grant["url"].split("#practice=")[1]
            status, _, cookies = await post("/exchange", {"token": token})
            assert status == 200
            cookie = cookies["__Host-judgeiq"]
            assert (
                cookie["httponly"]
                and cookie["secure"]
                and cookie["samesite"] == "Strict"
            )
            browser = {**HEADERS, "Cookie": f"__Host-judgeiq={cookie.value}"}
            assert (await post("/exchange", {"token": token}))[0] == 400
            assert (await post("/history", {}))[0] == 401
            assert (
                await post(
                    "/history", {}, {**browser, "Origin": "https://other.example"}
                )
            )[0] == 403
            await post("/coach", {"goal": 90}, browser)
            _, result, _ = await post(
                "/evaluate", {"text": "Students waste time finding tutors."}, browser
            )
            assert result["result"]["coaching"]["goal"]["target"] == 90
            assert (
                await post(
                    "/bridge/results",
                    {"owner": "wrong-owner", "code": grant["code"]},
                    agent,
                )
            )[0] == 404
        judge.sessions.clear()
        async with TestClient(TestServer(build())) as restarted:
            async with restarted.post(
                "/bridge/results",
                headers=agent,
                json={"owner": "test-owner", "code": grant["code"]},
            ) as response:
                saved = await response.json()
                assert saved["attempts"][0]["attempt_id"] == result["attempt_id"]
            async with restarted.post(
                "/evaluate",
                headers=browser,
                json={"text": "Students waste time finding tutors."},
            ) as response:
                repeated = await response.json()
                assert repeated["attempt_id"] == result["attempt_id"]
            async with restarted.post("/delete", headers=browser, json={}) as response:
                assert response.status == 200
            async with restarted.post(
                "/bridge/results",
                headers=agent,
                json={"owner": "test-owner", "code": grant["code"]},
            ) as response:
                assert response.status == 404
        infer.assert_not_called()

    asyncio.run(exercise())


def test_unified_dashboard_routes_and_patchbay(tmp_path, monkeypatch):
    class Response:
        status_code = 200
        content = b'{"snapshots":["NVDA"]}'

        def __init__(self):
            self.headers = {"content-type": "application/json"}

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def request(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(unified.httpx, "AsyncClient", Client)
    build = lambda: create_app(ORIGIN, SECRET, tmp_path / "results.sqlite")

    async def exercise():
        async with TestClient(TestServer(build())) as web:
            async with web.get("/", headers={"Host": "judgeiq.example"}) as response:
                assert response.status == 200
                assert "AgentIQ" in await response.text()
            async with web.get("/judge/", headers={"Host": "judgeiq.example"}) as response:
                assert response.status == 200
                assert "JudgeIQ" in await response.text()
            async with web.get(
                "/earnings/api/status", headers={"Host": "judgeiq.example"}
            ) as response:
                assert response.status == 200
                assert (await response.json())["snapshots"] == ["NVDA"]
            async with web.post(
                "/api/patchbay",
                headers=HEADERS,
                json={
                    "source": {"tkr": "NVDA"},
                    "required": ["symbol"],
                    "explicit": {"symbol": "tkr"},
                },
            ) as response:
                assert response.status == 200
                assert (await response.json())["valid"]
            async with web.get(
                "/api/activity", headers={"Host": "judgeiq.example"}
            ) as response:
                events = (await response.json())["events"]
                assert any(event["source"] == "patchbay" for event in events)
                assert any(event["source"] == "earningsiq" for event in events)

    asyncio.run(exercise())
