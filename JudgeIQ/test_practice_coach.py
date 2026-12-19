import asyncio
import sys
from unittest.mock import AsyncMock

from hosted_agent import bundle


def test_opt_in_tracking_updates_summary_and_scheduled_coaching(tmp_path, monkeypatch):
    import importlib.util

    bundle.stage(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ("practice_coach", "practice"):
        spec = importlib.util.spec_from_file_location(name, tmp_path / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
    coach = sys.modules["practice_coach"]
    account = {"timezone": "UTC", "jobs": {}}
    attempt = {
        "attempt_id": "a",
        "overall_score": 45,
        "assessed_weight_pct": 100,
        "comparison": None,
        "coaching": {"criterion_id": "technical"},
        "transcript": "Test transcript remains in the original session.",
    }
    calls = AsyncMock(
        side_effect=[
            ({"attempts": [attempt]}, None),
            ({"attempts": [{**attempt, "attempt_id": "b", "overall_score": 91}]}, None),
        ]
    )
    monkeypatch.setattr(coach, "bridge", calls)

    async def exercise():
        now = 1766139000  # Synthetic scheduling clock at 09:00 UTC.
        await coach.coach_command("My presentation is tomorrow", account, now, "owner")
        await coach.coach_command("Help me reach a score of 90", account, now, "owner")
        await coach.coach_command("Remind me to practice", account, now, "owner")
        assert (
            "technical"
            in (
                await coach.coach_command(
                    "Track practice results abcdefghijklmnop", account, now, "owner"
                )
            )[0]
        )
        assert "transcript" not in str(account)
        assert coach.plan_for(account, now)[0] is False
        await coach.remind(account, now + 60)
        assert coach.plan_for(account, now + 60)[0] is True
        assert not account["jobs"]
        await coach.coach_command(
            "Delete my coaching history", account, now + 60, "owner"
        )
        assert "practice" not in account

    asyncio.run(exercise())
