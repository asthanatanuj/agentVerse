"""Persistent spend reservations for one Agentverse hosted runtime."""

import json
import os
import time
from contextvars import ContextVar
from copy import deepcopy
from uuid import uuid4

from billing import Blocked as Blocked  # noqa: PLC0414
from billing import amount, bound

HOSTED_HTTP = True
STORAGE_KEY = "judgeiq_budget_v1"
LIFETIME = 1_000_000_000
DEVELOPMENT = 700_000_000
active_storage = ContextVar("judgeiq_active_storage", default=None)


def mode():
    storage = active_storage.get()
    if storage is None:
        return "offline"
    return load(storage)[1]


def load(storage):
    try:
        raw = storage.get(STORAGE_KEY)
        state = json.loads(raw) if isinstance(raw, str) else deepcopy(raw)
        scope = state["scope"]
        if state["version"] != 1 or scope not in ("test", "production"):
            raise ValueError
        if (
            state["allocation"] != os.getenv("JUDGEIQ_HOSTED_ALLOCATION_ID")
            or not state["allocation"]
        ):
            raise ValueError
        history = state["tasks"]
        if not isinstance(history, dict) or len(history) > 500:
            raise ValueError
        return state, scope
    except Exception:  # noqa: BLE001 - storage failures must fail closed
        raise Blocked(
            "Hosted billing is unavailable. Use the free text checklist."
        ) from None


def save(storage, state):
    try:
        encoded = json.dumps(state, separators=(",", ":"))
        storage.set(STORAGE_KEY, encoded)
        if storage.get(STORAGE_KEY) != encoded:
            raise ValueError
    except Exception:  # noqa: BLE001 - storage failures must fail closed
        raise Blocked(
            "Hosted spend could not be recorded. Paid calls are locked."
        ) from None


def reserve(fingerprint, task):
    storage = active_storage.get()
    state, scope = load(storage)
    if not os.getenv("RUNWARE_API_KEY", "").strip():
        raise Blocked("Hosted Runware credentials are unavailable.")
    hold = bound(task)
    if not 0 < hold <= amount("0.63"):
        raise Blocked("Hosted per-request limit exceeded.")
    history = state["tasks"]
    if fingerprint in history:
        raise Blocked(
            "This task already ran. Reuse the original session or use a different pitch."
        )
    if any(row["status"] != "settled" for row in history.values()):
        raise Blocked("A previous charge is unresolved. Paid calls are locked.")
    now = int(time.time())
    if (
        len(history) >= 500
        or sum(row["time"] > now - 60 for row in history.values()) >= 10
    ):
        raise Blocked("Hosted request limit reached.")
    total = sum(row["actual"] for row in history.values())
    tests = sum(row["actual"] for row in history.values() if row["scope"] == "test")
    if total + hold > LIFETIME or (scope == "test" and tests + hold > DEVELOPMENT):
        raise Blocked(
            "Hosted Runware capacity is exhausted. Use the free text checklist."
        )
    uid = str(uuid4())
    history[fingerprint] = {
        "uid": uid,
        "scope": scope,
        "reserved": hold,
        "actual": None,
        "status": "pending",
        "time": now,
    }
    save(storage, state)
    return uid


def settle(uid, cost):
    storage = active_storage.get()
    state, _ = load(storage)
    row = next((row for row in state["tasks"].values() if row["uid"] == uid), None)
    if not row or row["status"] != "pending":
        raise Blocked("Unknown or closed hosted task.")
    try:
        actual = amount(cost)
    except Blocked:
        actual = None
    row["actual"] = actual
    row["status"] = (
        "unknown"
        if actual is None
        else "settled"
        if actual <= row["reserved"]
        else "overrun"
    )
    save(storage, state)
    if row["status"] != "settled":
        raise Blocked("Hosted charge needs reconciliation. Paid calls are locked.")
