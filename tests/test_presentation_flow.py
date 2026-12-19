import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from agentiq_notifications import load, save

from agents.earningsiq.presentation_flow import (
    EXPECTED,
    FACT,
    PATCH,
    process,
    receipt,
    start,
)


class Storage(dict):
    def set(self, key, value):
        self[key] = value


def mapping(symbol, confidence):
    return json.dumps(
        {
            "ok": True,
            "valid": True,
            "result": {"symbol": symbol, "quarter_revenue_billions": 115.8},
            "report": {
                "missing_required": [],
                "mappings": [
                    {"from": "symbol", "to": "symbol", "conf": confidence},
                    {
                        "from": "quarter_revenue_billions",
                        "to": "quarter_revenue_billions",
                        "conf": 1,
                    },
                ],
            },
        }
    )


def test_approved_repair_then_waits_once_for_fact_checker():
    store = Storage()
    settings = {
        "judgeiq": {"link": "local-test-only"},
        "paused": False,
        "revision": 0,
        "jobs": {},
    }
    assert start(settings, 1000, True)[1]
    save(store, {"account": settings})
    ctx = SimpleNamespace(
        storage=store, session=uuid4(), send=AsyncMock(), logger=Mock()
    )

    async def exercise():
        await process(ctx, now=1001)
        assert ctx.send.call_args.args[0] == PATCH
        assert not receipt(ctx, FACT, mapping("115.8", 0.04), now=1002)
        assert receipt(ctx, PATCH, mapping("115.8", 0.04), now=1002)
        assert load(store)["account"]["presentation"]["stage"] == "repair"
        ctx.session = uuid4()
        await process(ctx, now=1003)
        assert json.loads(ctx.send.call_args.args[1].text())["source"] == EXPECTED
        assert receipt(ctx, PATCH, mapping("NVDA", 1), now=1004)
        assert any(key.startswith("schema:") for key in load(store)["account"]["jobs"])
        ctx.session = uuid4()
        await process(ctx, now=1005)
        assert ctx.send.call_args.args[0] == FACT
        await process(ctx, now=1006)
        assert ctx.send.await_count == 3
        await process(ctx, now=1051)
        run = load(store)["account"]["presentation"]
        assert (
            run["status"] == "blocked" and "No automatic retry" in run["progress"][-1]
        )
        assert ctx.send.await_count == 3

    asyncio.run(exercise())


def test_clean_responses_are_correlated_through_judge_receipt():
    from agents.earningsiq.presentation_flow import JUDGE, PITCH

    store = Storage()
    settings = {
        "judgeiq": {"link": "local-test-only"},
        "paused": False,
        "revision": 0,
        "jobs": {},
    }
    assert start(settings, 1000, True)[1]
    save(store, {"account": settings})
    ctx = SimpleNamespace(
        storage=store, session=uuid4(), send=AsyncMock(), logger=Mock()
    )

    async def exercise():
        await process(ctx, now=1001)
        assert receipt(ctx, PATCH, mapping("115.8", 0.04), now=1002)
        ctx.session = uuid4()
        await process(ctx, now=1003)
        assert receipt(ctx, PATCH, mapping("NVDA", 1), now=1004)
        ctx.session = uuid4()
        await process(ctx, now=1005)
        assert receipt(
            ctx, FACT, "**Verdict:** TRUE\nSupported by the source.", now=1006
        )
        ctx.session = uuid4()
        await process(ctx, now=1007)
        assert receipt(
            ctx,
            PITCH,
            "NVIDIA reported $115.8 billion of quarterly revenue. This briefing covers the company’s reported result.",
            now=1008,
        )
        ctx.session = uuid4()
        await process(ctx, now=1009)
        run = load(store)["account"]["presentation"]
        assert receipt(
            ctx,
            JUDGE,
            json.dumps(
                {"kind": "agentiq.prepared", "id": run["id"], "result": "saved"}
            ),
            now=1010,
        )
        state = load(store)["account"]
        assert state["presentation"]["status"] == "complete"
        assert any(key.endswith(":complete") for key in state["jobs"])
        assert ctx.send.await_count == 5

    asyncio.run(exercise())
