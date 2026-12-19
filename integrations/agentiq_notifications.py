"""Persistent opt-in notifications for a single hosted agent runtime."""

import hashlib
import json
import os
import re
import time
from datetime import datetime
from secrets import compare_digest, randbelow, token_urlsafe
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

KEY = "agentiq_notifications_v1"
KEY_RE = re.compile(r"[A-Za-z0-9_-]{32}")
INBOX_LIMIT = 30
ACCOUNT_LIMIT = 100


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def load(storage):
    state = storage.get(KEY)
    if state is None:
        return {}
    result = json.loads(state)
    if not isinstance(result, dict):
        raise TypeError("Invalid notification storage.")
    return result


def save(storage, state):
    value = json.dumps(state, separators=(",", ":"))
    storage.set(KEY, value)
    if storage.get(KEY) != value:
        raise RuntimeError("Notification write failed.")


def add_job(account, identifier, message, at, *, silent=False):
    if identifier in account["jobs"]:
        return False
    inbox = account["jobs"]
    if len(inbox) >= INBOX_LIMIT:
        removable = next(
            (
                key
                for key, job in inbox.items()
                if job["status"] not in ("pending", "sending")
            ),
            None,
        )
        if removable is None:
            return False
        inbox.pop(removable)
    inbox[identifier] = {
        "at": at,
        "message": message[:600],
        "status": "inbox" if silent else "pending",
        "tries": 0,
    }
    return True


def quiet(account, now):
    start, end = account["quiet"]
    if start == end:
        return False
    hour = datetime.fromtimestamp(now, ZoneInfo(account["timezone"])).hour
    return start <= hour < end if start < end else hour >= start or hour < end


async def publish(topic, title, message, client):
    # Always post JSON over TLS. The secret topic never appears in a URL.
    headers = {}
    token = os.getenv("AGENTIQ_NTFY_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = await client.post(
        "https://ntfy.sh",
        headers=headers,
        json={"topic": topic, "title": title, "message": message},
    )
    if response.status_code == 429:
        return "rate_limited", None
    if not response.is_success:
        return "rejected", None
    return "accepted", response.json()["id"]


async def tick(storage, brand, plan=None, *, now=None):
    now = int(time.time()) if now is None else now
    state = load(storage)
    count = 0
    for identifier, initial in list(state.items()):
        if initial["verified"] and not initial["paused"]:
            if plan is not None:
                await plan(initial, now)
                # No overlapping intervals are used. Re-read after awaits before
                # merging or handling commands so cancellation takes precedence.
                fresh = load(storage)
                if fresh.get(identifier, {}).get("revision") != initial["revision"]:
                    continue
                fresh[identifier] = initial
                save(storage, fresh)
            for event in list(initial["jobs"]):
                fresh = load(storage)
                account = fresh.get(identifier)
                if not account or not account["verified"] or account["paused"]:
                    break
                job = account["jobs"].get(event)
                if (
                    not job
                    or job["status"] != "pending"
                    or job["at"] > now
                    or quiet(account, now)
                ):
                    continue
                if count >= 3:
                    return count
                count += 1
                job["tries"] += 1
                job["status"] = "sending"
                save(storage, fresh)
                try:
                    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                        # Public topics carry only this fixed non-sensitive text.
                        kind = (
                            "Scheduled notification test."
                            if event.startswith("test:")
                            else "You have an update. Open your agent to view it."
                        )
                        status, provider_id = await publish(
                            account["topic"], brand, kind, client
                        )
                except (httpx.HTTPError, ValueError, KeyError):
                    status, provider_id = "unknown", None
                fresh = load(storage)
                job = fresh.get(identifier, {}).get("jobs", {}).get(event)
                if not job or job["status"] != "sending":
                    continue
                if status == "rate_limited" and job["tries"] < 3:
                    job.update(status="pending", at=now + 60 * 2 ** job["tries"])
                else:
                    job.update(status=status, provider_id=provider_id, checked_at=now)
                save(storage, fresh)
    return count


def private_account(storage, text):
    """Require a user-held capability; a gateway sender is not an identity."""
    command, separator, key = text.strip().rpartition(" key ")
    if not separator or not KEY_RE.fullmatch(key):
        return text, None, None
    identifier = digest(key)
    return command, identifier, load(storage).get(identifier)


def update(storage, identifier, account):
    state = load(storage)
    if identifier not in state:
        raise ValueError("Unknown notification account.")
    account["revision"] += 1
    state[identifier] = account
    save(storage, state)


async def command(storage, brand, text, extra=None):
    low = text.strip().lower()
    now = int(time.time())
    if low == "connect phone notifications":
        return "Use a private chat. Send Connect phone privately to create a private access key and a random ntfy topic for generic mobile notifications."
    if low == "connect phone privately":
        state = load(storage)
        for identifier, account in list(state.items()):
            if not account["verified"] and now - account["created"] > 900:
                del state[identifier]
        if len(state) >= ACCOUNT_LIMIT:
            return "Notification setup is temporarily full."
        key = token_urlsafe(24)
        topic = "agentiq-" + token_urlsafe(24)
        state[digest(key)] = {
            "created": now,
            "topic": topic,
            "verified": False,
            "paused": True,
            "revision": 0,
            "timezone": "UTC",
            "quiet": [22, 7],
            "jobs": {},
        }
        save(storage, state)
        return (
            f"In the ntfy phone app, subscribe to topic `{topic}` privately. "
            f"Then send `Send pairing challenge key {key}`. Save the key for future commands. "
            "Pairing expires after 15 minutes. Generic mobile notifications use random unlisted topics."
        )
    body, identifier, account = private_account(storage, text)
    action = body.strip().lower()
    if not account:
        if identifier:
            return "This notification or coaching key is invalid."
        if (
            action.startswith(
                (
                    "send pairing",
                    "confirm phone",
                    "notification settings",
                    "scheduled test",
                )
            )
            or "scheduled test" in action
        ):
            return "Connect phone notifications first, then append ` key YOUR_KEY` to the command."
        return None
    if not account["verified"]:
        if now - account["created"] > 900:
            return "Pairing expired. Connect phone notifications again."
        if action == "send pairing challenge":
            if account.get("challenge_until", 0) > now + 240:
                return "Wait one minute before requesting another challenge."
            code = f"{randbelow(1_000_000):06}"
            account["challenge"] = digest(code)
            account["challenge_until"] = now + 300
            account["challenge_tries"] = 0
            update(storage, identifier, account)
            try:
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    status, _ = await publish(
                        account["topic"], brand, f"Pairing code: {code}", client
                    )
            except (httpx.HTTPError, ValueError, KeyError):
                status = "unknown"
            return (
                "On the phone, read the pairing code, then send `Confirm phone CODE key YOUR_KEY`."
                if status == "accepted"
                else "The phone provider did not confirm the pairing message."
            )
        confirm = re.fullmatch(r"confirm phone (\d{6})", action)
        if (
            confirm
            and account.get("challenge_until", 0) > now
            and account.get("challenge_tries", 5) < 5
        ):
            if compare_digest(digest(confirm[1]), account.get("challenge", "")):
                account.update(verified=True, paused=False)
                account.pop("challenge", None)
                update(storage, identifier, account)
                return "Phone notifications enabled. Set your timezone and quiet hours, then send a scheduled test notification."
            account["challenge_tries"] += 1
            update(storage, identifier, account)
            return "Pairing code did not match."
        return "Complete the phone pairing first."
    changed = False
    if action in ("pause notifications", "unsubscribe notifications"):
        account["paused"] = True
        if action.startswith("unsubscribe"):
            for job in account["jobs"].values():
                if job["status"] == "pending":
                    job["status"] = "cancelled"
        reply, changed = "Notifications paused.", True
    elif action == "resume notifications":
        account["paused"] = False
        reply, changed = "Notifications resumed.", True
    elif action == "delete notification account":
        state = load(storage)
        state.pop(identifier, None)
        save(storage, state)
        return "Notification account and saved inbox deleted."
    elif action == "rotate notification topic":
        account.update(
            topic="agentiq-" + token_urlsafe(24),
            verified=False,
            paused=True,
            created=now,
            challenge_until=0,
        )
        update(storage, identifier, account)
        return f"Subscribe privately in ntfy to `{account['topic']}`, then request a new pairing challenge using your existing key."
    elif action.startswith("timezone "):
        zone = body.split(maxsplit=1)[1].strip()
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            return "Use an IANA timezone such as America/Los_Angeles."
        account["timezone"] = zone
        reply, changed = f"Timezone set to {zone}.", True
    elif match := re.fullmatch(r"quiet hours (\d{1,2})-(\d{1,2})", action):
        start, end = map(int, match.groups())
        if not (0 <= start <= 23 and 0 <= end <= 23):
            return "Use hours from 0 to 23."
        account["quiet"] = [start, end]
        reply, changed = "Quiet hours updated.", True
    elif "scheduled test" in action:
        if account["paused"]:
            return "Resume notifications before scheduling a test."
        if not add_job(
            account, f"test:{now // 300}", "Scheduled demo notification.", now + 25
        ):
            return "A test is already scheduled in this five-minute window."
        reply, changed = (
            "Test queued for the next scheduler tick after 25 seconds. Quiet hours still apply.",
            True,
        )
    elif action in ("show pending alerts", "notification inbox", "show alert inbox"):
        return (
            "\n".join(
                f"{job['status']} · {job['message']}"
                for job in list(account["jobs"].values())[-10:]
            )
            or "The inbox is empty."
        )
    elif action == "notification settings":
        start, end = account["quiet"]
        return f"{'Paused' if account['paused'] else 'Enabled'} · {account['timezone']} · Quiet {start:02d}:00–{end:02d}:00"
    elif extra is not None:
        reply, changed = await extra(body, account, now)
        if (
            changed
            and load(storage).get(identifier, {}).get("revision") != account["revision"]
        ):
            return "Settings changed while this request ran. Please try again."
    else:
        return None
    if changed:
        update(storage, identifier, account)
    return reply
