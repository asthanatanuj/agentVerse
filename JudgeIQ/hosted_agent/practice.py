"""Connect the hosted chat agent to the authorized website result store."""

import json
import os
import re

import httpx
from uagents_core.contrib.protocols.chat import MetadataContent

CODE = re.compile(r"[A-Za-z0-9_-]{16}")


async def bridge(action, sender, code=None):
    base = os.getenv("JUDGEIQ_VERIFIED_PRACTICE_URL", "").rstrip("/")
    secret = os.getenv("JUDGEIQ_BRIDGE_SECRET", "")
    if not base.startswith("https://") or not secret:
        return None, "Voice practice is unavailable right now."
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
            response = await client.post(
                f"{base}/bridge/{action}",
                headers={"Authorization": "Bearer " + secret},
                json={"owner": sender, "code": code},
            )
        if response.status_code != 200:
            return None, response.json().get(
                "error", "Practice is unavailable right now."
            )
        return response.json(), None
    except (httpx.HTTPError, ValueError):
        return None, "The practice website could not be reached. Try again later."


def request(text):
    command = text.lower().strip("/ .!?")
    if command in {
        "practice",
        "start practice",
        "voice practice",
        "start",
        "record a pitch",
        "start my pitch practice",
        "start my practice",
        "start pitch practice",
        "start a pitch practice",
        "pitch practice",
        "new practice",
    }:
        return "create", None
    prefix = re.fullmatch(
        r"(?:my |get )?results?\s+([A-Za-z0-9_-]{16})", text, re.IGNORECASE
    )
    if prefix:
        return "results", prefix[1]
    if text.startswith("{"):
        try:
            payload = json.loads(text)
            code = payload.get("code", "")
            if payload.get("action") == "results" and CODE.fullmatch(code):
                return "results", code
        except (ValueError, AttributeError, TypeError, RecursionError):
            pass
    return None, None


def scorecard(data, code):
    attempts = data["attempts"]
    last = attempts[-1]
    names = {item["id"]: item["name"] for item in last["rubric"]["criteria"]}
    score = last["overall_score"]
    plan = last.get("coaching", {})
    change = last.get("comparison")
    title = f"{score}/100" if score is not None else "Score unverified"
    progress = f"Attempt {len(attempts)} · Target {data['goal']}/100"
    if change:
        progress += f" · {change['delta']:+d} points"
    labels = [
        (
            names[mark["id"]],
            f"{mark['score']}/100" if mark["score"] is not None else "Unverified",
        )
        for mark in last["criteria"]
    ]
    fix = (last.get("improvements") or [""])[0]
    next_step = (
        "Coaching is paused."
        if data["paused"]
        else plan.get("exercise") or plan.get("reason", "")
    )
    narration = (
        " · Narration saved on the website" if data.get("narration_ready") else ""
    )
    lines = [
        f"**{title}** · {last['assessed_weight_pct']}% assessed",
        progress + narration,
    ]
    lines.extend(f"{label} · {value}" for label, value in labels)
    if fix:
        lines.append("Top fix · " + fix)
    if next_step and next_step != fix:
        lines.append("Next action · " + next_step)

    def text(value):
        return {"type": "text", "value": value}

    sections = [
        {"type": "heading", "value": title, "level": 2},
        text(progress),
        {
            "type": "section",
            "title": "Rubric",
            "children": [text(f"{label} · {value}") for label, value in labels],
        },
    ]
    advice = [
        text(value) for value in (fix, next_step if next_step != fix else "") if value
    ]
    if advice:
        sections.append({"type": "section", "title": "Coaching", "children": advice})
    sections.append(
        {
            "type": "button",
            "label": "Refresh results",
            "action": {"selection": {"action": "results", "code": code}},
        }
    )
    card = MetadataContent(
        metadata={
            "card_protocol_version": "1",
            "requires_card_interaction": "true",
            "card_kind": "custom",
            "is_terminal": "true",
            "card_payload": json.dumps(
                {"root": {"type": "group", "direction": "column", "children": sections}}
            ),
        }
    )
    return "\n\n".join(lines), card
