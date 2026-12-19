"""Persistent, consented practice goals based on saved JudgeIQ results."""

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from agentiq_collab import new_link
from agentiq_notifications import add_job
from practice import bridge


def plan_for(account, now):
    profile = account.get("practice", {})
    results = profile.get("progress", [])
    last = results[-1] if results else {}
    target = profile.get("target", 85)
    score = last.get("score")
    if score is not None and last.get("coverage") == 100 and score >= target:
        return (
            True,
            "Your latest fully assessed result meets the target. Rehearse once at normal pace if you choose.",
        )
    today = datetime.fromtimestamp(now, ZoneInfo(account["timezone"])).date()
    remaining = (
        (date.fromisoformat(profile["deadline"]) - today).days
        if profile.get("deadline")
        else None
    )
    minutes = profile.get("minutes", 15)
    material = account.get("prep_material", {})
    focus = last.get("gap") or (
        f"explaining the public filing evidence for {material['ticker']}"
        if material
        else "an opening that states the audience and the problem"
    )
    if remaining is not None and remaining <= 0:
        return (
            False,
            f"Use your next {minutes} minutes for one timed run and focus on {focus}.",
        )
    if remaining == 1:
        return (
            False,
            f"Your presentation is tomorrow. Spend {minutes} minutes on one timed run and one correction for {focus}.",
        )
    return (
        False,
        f"Practice for {minutes} minutes. Work on {focus}, record one timed run, then review the saved score.",
    )


def save_progress(profile, data, now):
    progress = profile["progress"]
    existing = {item["id"] for item in progress}
    for attempt in data["attempts"]:
        if attempt["attempt_id"] not in existing:
            coaching = attempt.get("coaching", {})
            progress.append(
                {
                    "id": attempt["attempt_id"],
                    "score": attempt["overall_score"],
                    "coverage": attempt["assessed_weight_pct"],
                    "gap": coaching.get("criterion_id"),
                    "saved": now,
                    "change": (attempt.get("comparison") or {}).get("delta"),
                }
            )
    profile["progress"] = progress[-12:]


async def coach_command(body, account, now, sender):
    profile = account.setdefault(
        "practice", {"target": 85, "progress": [], "reminders": False}
    )
    today = datetime.fromtimestamp(now, ZoneInfo(account["timezone"])).date()
    action = body.lower()
    if action == "create preparation link":
        token = new_link(account, now)
        return (
            f"Use `Link JudgeIQ {token} key YOUR_EARNINGSIQ_KEY` in your private EarningsIQ chat. This permits public-filing preparation only and expires in seven days.",
            True,
        )
    if action == "remove preparation link":
        account.pop("prep_link", None)
        account.pop("prep_material", None)
        return "EarningsIQ handoff unlinked.", True
    if action == "my presentation is tomorrow":
        profile["deadline"] = (today + timedelta(days=1)).isoformat()
    elif match := re.fullmatch(r"presentation deadline (\d{4}-\d{2}-\d{2})", action):
        try:
            profile["deadline"] = date.fromisoformat(match[1]).isoformat()
        except ValueError:
            return "Use a real date in YYYY-MM-DD format.", False
    elif action.startswith("presentation topic "):
        topic = body[len("presentation topic ") :].strip()
        if not 1 <= len(topic) <= 120:
            return "Use a topic of 1–120 characters.", False
        profile["topic"] = topic
        return "Presentation topic saved privately.", True
    elif match := re.fullmatch(
        r"(?:help me reach a score of|target score) (\d{1,3})", action
    ):
        score = int(match[1])
        if not 1 <= score <= 100:
            return "Choose a target from 1 to 100.", False
        profile["target"] = score
    elif match := re.fullmatch(r"practice time (\d{1,3}) minutes?", action):
        minutes = int(match[1])
        if not 1 <= minutes <= 120:
            return "Choose 1 to 120 practice minutes.", False
        profile["minutes"] = minutes
    elif action in ("remind me to practice", "pause coaching"):
        profile["reminders"] = action != "pause coaching"
        if not profile["reminders"]:
            for identifier, job in account["jobs"].items():
                if identifier.startswith("practice:") and job["status"] == "pending":
                    job["status"] = "cancelled"
        return (
            "Practice reminders enabled."
            if profile["reminders"]
            else "Practice reminders paused."
        ), True
    elif action == "delete my coaching history":
        account.pop("practice", None)
        account.pop("prep_material", None)
        account.pop("prep_link", None)
        for identifier in list(account["jobs"]):
            if identifier.startswith("practice:"):
                del account["jobs"][identifier]
        return (
            "Coaching goals, progress and reminders deleted. Delete recording sessions separately on the website.",
            True,
        )
    elif match := re.fullmatch(
        r"(save|track) practice results ([A-Za-z0-9_-]{16})", body, re.IGNORECASE
    ):
        data, error = await bridge("results", sender, match[2])
        if error or (not data["attempts"] and match[1].lower() == "save"):
            return error or "No completed practice results.", False
        save_progress(profile, data, now)
        if match[1].lower() == "track":
            profile["tracking"] = {
                "owner": sender,
                "code": match[2],
                "expires": now + 86400,
            }
            return (
                "Private tracking enabled for this practice session for up to 24 hours. "
                + plan_for(account, now)[1],
                True,
            )
        return plan_for(account, now)[1], True
    elif action == "stop tracking practice results":
        profile.pop("tracking", None)
        return (
            "Automatic result imports paused. Your saved summary remains available.",
            True,
        )
    elif action == "show my presentation":
        material = account.get("prep_material", {})
        if not material.get("script"):
            return (
                "No presentation draft has been delivered to your coaching account.",
                False,
            )
        return material["script"] + "\n\nSource: " + material[
            "source"
        ] + "\n\n" + plan_for(account, now)[1], False
    elif action == "show my progress":
        recent = profile["progress"][-3:]
        if not recent:
            return (
                "No consented results yet. Send Save practice results CODE with your coaching key.",
                False,
            )
        summary = " → ".join(
            f"{item['score'] if item['score'] is not None else 'unverified'}/100 ({item['coverage']}% assessed)"
            for item in recent
        )
        return summary + "\n\n" + plan_for(account, now)[1], False
    elif action in (
        "create my practice schedule",
        "what should i improve today?",
        "what should i improve today",
    ):
        return plan_for(account, now)[1], False
    else:
        return None, False
    return plan_for(account, now)[1], True


async def remind(account, now):
    profile = account.get("practice", {})
    tracking = profile.get("tracking")
    if tracking and tracking["expires"] <= now:
        profile.pop("tracking", None)
    elif tracking:
        data, error = await bridge("results", tracking["owner"], tracking["code"])
        if not error:
            save_progress(profile, data, now)
    if not profile.get("reminders") or plan_for(account, now)[0]:
        return
    local = datetime.fromtimestamp(now, ZoneInfo(account["timezone"]))
    if local.hour < 9:
        return
    last = (profile.get("progress") or [{}])[-1]
    stalled = (
        not last
        or now - last["saved"] >= 48 * 3600
        or (last.get("change") is not None and last["change"] <= 0)
    )
    deadline = profile.get("deadline")
    soon = deadline and 0 <= (date.fromisoformat(deadline) - local.date()).days <= 1
    if stalled or soon:
        add_job(account, f"practice:{local.date()}", plan_for(account, now)[1], now)
