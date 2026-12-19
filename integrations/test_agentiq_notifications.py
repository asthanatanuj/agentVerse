import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import agentiq_notifications as service
import pytest


class Storage(dict):
    def set(self, key, value):
        self[key] = value


def account(**changes):
    return {
        "verified": True,
        "paused": False,
        "topic": "synthetic-topic",
        "quiet": [0, 0],
        "timezone": "UTC",
        "jobs": {},
        "revision": 0,
        **changes,
    }


@pytest.fixture
def transport(monkeypatch):
    @asynccontextmanager
    async def client(**kwargs):
        yield object()

    monkeypatch.setattr(service.httpx, "AsyncClient", client)
    sender = AsyncMock(return_value=("accepted", "synthetic-provider-id"))
    monkeypatch.setattr(service, "publish", sender)
    return sender


def test_persistent_schedule_deduplicates_and_hides_inbox_content(transport):
    store = Storage()
    entry = account()
    assert service.add_job(entry, "event:1", "private data", 120)
    assert not service.add_job(entry, "event:1", "duplicate", 120)
    service.save(store, {"account": entry})

    async def exercise():
        assert await service.tick(store, "JudgeIQ", now=119) == 0
        restarted = Storage(store)
        assert await service.tick(restarted, "JudgeIQ", now=120) == 1
        assert await service.tick(restarted, "JudgeIQ", now=121) == 0
        assert (
            service.load(restarted)["account"]["jobs"]["event:1"]["status"]
            == "accepted"
        )

    asyncio.run(exercise())
    assert transport.await_count == 1
    assert "private data" not in transport.await_args.args[2]


def test_pause_quiet_unverified_and_unknown_no_retry(transport):
    store = Storage()
    paused = account(paused=True)
    quiet = account(quiet=[1, 5])
    unpaired = account(verified=False)
    attempted = account()
    for entry in (paused, quiet, unpaired, attempted):
        service.add_job(entry, "test:0", "hello", 0)
    service.save(
        store,
        {
            "paused": paused,
            "quiet": quiet,
            "unpaired": unpaired,
            "attempted": attempted,
        },
    )
    transport.side_effect = service.httpx.ReadTimeout("ambiguous")

    async def exercise():
        assert await service.tick(store, "JudgeIQ", now=3600) == 1
        assert await service.tick(store, "JudgeIQ", now=3900) == 0
        assert service.load(store)["attempted"]["jobs"]["test:0"]["status"] == "unknown"

    asyncio.run(exercise())


def test_pairing_challenge_and_access_control(transport):
    store = Storage()

    async def exercise():
        start = await service.command(store, "JudgeIQ", "Connect phone privately")
        key = start.split("Send pairing challenge key ")[1].split("`")[0]
        assert (
            "pairing"
            in (
                await service.command(
                    store, "JudgeIQ", f"notification settings key {key}"
                )
            ).lower()
        )
        await service.command(store, "JudgeIQ", f"Send pairing challenge key {key}")
        code = transport.await_args.args[2].rsplit(" ", 1)[1]
        assert "did not match" in await service.command(
            store, "JudgeIQ", f"Confirm phone {(int(code) + 1) % 1000000:06} key {key}"
        )
        assert "enabled" in await service.command(
            store, "JudgeIQ", f"Confirm phone {code} key {key}"
        )
        assert "invalid" in await service.command(
            store, "JudgeIQ", f"notification inbox key {'x' * 32}"
        )
        assert "queued" in await service.command(
            store, "JudgeIQ", f"Send me a scheduled test reminder key {key}"
        )
        assert "already" in await service.command(
            store, "JudgeIQ", f"Send me a scheduled test reminder key {key}"
        )
        await service.command(store, "JudgeIQ", f"unsubscribe notifications key {key}")
        assert "cancelled" in await service.command(
            store, "JudgeIQ", f"notification inbox key {key}"
        )

    asyncio.run(exercise())
