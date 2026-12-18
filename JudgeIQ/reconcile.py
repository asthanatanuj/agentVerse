"""Operator-only recovery. Query one existing UUID and never submit a new generation."""

import asyncio
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

import ledger


async def recover(uid):
    with ledger.transaction() as db:
        if not db.execute(
            "SELECT 1 FROM tasks WHERE uid=? AND status IN ('pending','unknown')",
            (uid,),
        ).fetchone():
            raise ledger.Blocked("No unresolved reservation for that task.")
    key = os.getenv("RUNWARE_API_KEY")
    if not key:
        raise ledger.Blocked("Runware key missing.")
    try:
        async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
            response = await client.post(
                "https://api.runware.ai/v1",
                headers={"Authorization": f"Bearer {key}"},
                json=[{"taskType": "getResponse", "taskUUID": uid}],
            )
            response.raise_for_status()
            data = response.json(parse_float=str)["data"]
            match = next((r for r in data if r.get("taskUUID") == uid), None)
            if (
                not match
                or match.get("status") != "success"
                or match.get("cost") is None
            ):
                raise ledger.Blocked(
                    "Final cost unavailable. Check dashboard. Reservation retained."
                )
            ledger.settle(uid, match["cost"], reconcile=True)
    except (KeyError, ValueError, AttributeError, TypeError, httpx.HTTPError):
        raise ledger.Blocked("Status check failed. Reservation retained.") from None


if __name__ == "__main__":
    load_dotenv(Path(__file__).with_name(".env"))
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python reconcile.py TASK_UUID")
    try:
        asyncio.run(recover(sys.argv[1]))
        ledger.report()
    except ledger.Blocked as exc:
        raise SystemExit(str(exc)) from None
