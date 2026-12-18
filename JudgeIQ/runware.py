import asyncio
import os
from uuid import uuid4

import httpx


class JudgeError(Exception):
    """Safe to show callers."""


async def infer(task, field):
    key = os.getenv("RUNWARE_API_KEY", "").strip()
    if not key:
        raise JudgeError("Runware key missing. Send a text pitch for a local estimate.")
    uid = str(uuid4())
    body = dict(task, taskUUID=uid, deliveryMethod="sync")
    try:
        async with asyncio.timeout(185), httpx.AsyncClient(timeout=130) as client:
            while True:
                response = await client.post(
                    "https://api.runware.ai/v1",
                    headers={"Authorization": f"Bearer {key}"},
                    json=[body],
                )
                response.raise_for_status()
                payload = response.json()
                if payload.get("errors"):
                    raise JudgeError(
                        "Runware rejected the task. Check inputs and account limits."
                    )
                result = payload["data"][0]
                if result.get("status") == "processing":
                    await asyncio.sleep(2)
                    body = {"taskType": "getResponse", "taskUUID": uid}
                    continue
                value = result[field]
                if isinstance(value, str) and value.strip():
                    return value
                raise JudgeError("Empty Runware response.")
    except httpx.HTTPStatusError as exc:
        raise JudgeError(
            f"Runware HTTP {exc.response.status_code}. Check credentials, quota and input."
        ) from None
    except (TimeoutError, httpx.TimeoutException):
        raise JudgeError("Runware timed out.") from None
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
    ):
        raise JudgeError("Could not retrieve a valid Runware result.") from None
