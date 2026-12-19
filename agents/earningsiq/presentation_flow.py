"""Bounded NVIDIA presentation workflow for existing agents over ACP."""

import json
import re
import time
from secrets import token_urlsafe

from agentiq_collab import JUDGE, decode
from agentiq_notifications import add_job, load, update
from patchbay_policy import map_required
from uagents_core.contrib.protocols.chat import (
    ChatMessage,
    EndSessionContent,
    TextContent,
)

PATCH = "agent1qdrt2knpchq3czpjr3njajzz7p3h0vgpmqfxdg4uwxj8z7uw7hakk0ps7j3"
FACT = "agent1qv6zcpamkq54hs2cnrfhcf86c63pfjrwknh36ckavuxaf44x85j7ujr3p9c"
PITCH = "agent1qtukyl3007hxz9qa90hudd5956x9ryc2ds3fz07whce8a800xcjv7yz8hu6"
SOURCE = "https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-third-quarter-fiscal-2027/"
CLAIM = "NVIDIA reported revenue of $115.8 billion for its Q3 fiscal 2027 quarter ended October 25, 2026."
EXPECTED = {"symbol": "NVDA", "quarter_revenue_billions": 115.8}
CONTRACT = {"symbol": "string!", "quarter_revenue_billions": "number!"}
DESTINATION = {
    "patch": PATCH,
    "repair": PATCH,
    "fact": FACT,
    "writer": PITCH,
    "judge": JUDGE,
}
STAGES = ("patch", "repair", "fact", "writer", "judge")
ACTIVE = ("queued", "waiting")


def start(account, now, demo):
    previous = account.get("presentation", {})
    if not account.get("judgeiq", {}).get("link"):
        return "Link JudgeIQ before starting a presentation workflow.", False
    if account["paused"]:
        return "Resume notifications before starting the workflow.", False
    if previous.get("status") in ACTIVE or previous.get("created", 0) > now - 300:
        return (
            "A run is active or was started in the last five minutes. Say Presentation status.",
            False,
        )
    account["presentation"] = {
        "id": token_urlsafe(12),
        "created": now,
        "status": "queued",
        "stage": "patch",
        "demo": demo,
        "progress": [],
        "source": SOURCE,
        "claim": CLAIM,
    }
    return (
        "NVIDIA preparation queued. I’ll use NVIDIA’s published Q3 fiscal 2027 release and post progress here. SEC monitoring requires a configured SEC contact.",
        True,
    )


def report_status(account):
    run = account.get("presentation", {})
    if not run:
        return "No presentation workflow has been started."
    fields = [f"NVIDIA preparation · {run['status']} · {run['id']}"]
    fields.extend(run["progress"])
    if run["status"] == "waiting":
        fields.append(f"Waiting for {run['stage']}.")
    if run.get("script"):
        fields.extend(("Draft from Pitch (@coby-pitch)", run["script"]))
    fields.append("Source: " + run["source"])
    return "\n\n".join(fields)


def patch_request(run):
    raw = {
        "tkr": EXPECTED["symbol"],
        "revenue_bn": EXPECTED["quarter_revenue_billions"],
    }
    if run["stage"] == "repair":
        # Only these two explicitly approved, reversible aliases may be used.
        corrected = map_required(
            raw,
            CONTRACT,
            explicit={"symbol": "tkr", "quarter_revenue_billions": "revenue_bn"},
        )
        if not corrected["valid"]:
            raise ValueError("Unable to recover the required fields.")
        raw = corrected["output"]
    return {
        "patchbay": "1",
        "op": "adapt",
        "format": "json",
        "source": raw,
        "target_schema": CONTRACT,
    }


def read_patch(text, repaired):
    try:
        result = json.loads(text)
        rows = result["report"]["mappings"]
        output = result["result"]
        expected_inputs = (
            {key: key for key in CONTRACT}
            if repaired
            else {"symbol": "tkr", "quarter_revenue_billions": "revenue_bn"}
        )
        valid = (
            result.get("valid") is True
            and result.get("ok") is True
            and not result["report"]["missing_required"]
            and output == EXPECTED
            and isinstance(output["quarter_revenue_billions"], (float, int))
            and not isinstance(output["quarter_revenue_billions"], bool)
            and len(rows) == len(CONTRACT)
            and all(
                any(
                    row.get("to") == target
                    and row.get("from") == source
                    and row.get("conf", 0) >= 0.85
                    for row in rows
                )
                for target, source in expected_inputs.items()
            )
        )
        if valid:
            return None
        low = sorted(
            {
                row["to"]
                for row in rows
                if row.get("to") in CONTRACT and row.get("conf", 0) < 0.85
            }
        )
        return "Patchbay validation rejected" + (
            f" low-confidence fields: {', '.join(low)}."
            if low
            else " missing, misrouted, or unchecked fields."
        )
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return "Patchbay returned an unrecognized validation result."


def finish(account, run, now, status, description):
    run["status"] = status
    run["progress"].append(description)
    # An opt-in generic mobile push leads to this private, sourced inbox item.
    add_job(account, f"presentation:{run['id']}:{status}", description, now)


def advance(run, stage, reason):
    run.update(status="queued", stage=stage)
    run["progress"].append(reason)


def outbound(account, run):
    stage = run["stage"]
    if stage in ("patch", "repair"):
        return json.dumps(patch_request(run))
    source = f"{CLAIM}\nSource: {SOURCE}\nRequest ID: {run['id']}."
    if stage == "fact":
        return (
            "Fact check this single historical claim using the supplied NVIDIA release evidence only. Reply with one verdict and an explanation.\n"
            + source
        )
    if stage == "writer":
        return (
            "Write a short information-only investor briefing for a practice presentation. "
            "Use only the sourced revenue claim. No advice, forward-looking claims or additional figures. "
            "Return just the spoken script.\n" + source
        )
    return json.dumps(
        {
            "kind": "agentiq.prepare",
            "id": run["id"],
            "link": account["judgeiq"]["link"],
            "ticker": "NVDA",
            "source": SOURCE,
            "script": run["script"],
        }
    )


async def process(ctx, now=None):
    now = int(time.time()) if now is None else now
    state = load(ctx.storage)
    for identifier, account in state.items():
        run = account.get("presentation", {})
        if run.get("status") == "waiting":
            if run["until"] > now:
                return  # One in-flight request, across all accounts.
            finish(
                account,
                run,
                now,
                "blocked",
                f"{run['stage']} did not reply within the timeout. No automatic retry.",
            )
            update(ctx.storage, identifier, account)
            continue
        if run.get("status") != "queued" or account["paused"]:
            continue
        if not account.get("judgeiq", {}).get("link"):
            finish(account, run, now, "blocked", "JudgeIQ was unlinked.")
            update(ctx.storage, identifier, account)
            continue
        stage = run["stage"]
        outgoing = ChatMessage(
            content=[TextContent(text=outbound(account, run)), EndSessionContent()]
        )
        run.update(
            status="waiting",
            until=now + 45,
            session=str(ctx.session),
            request=str(outgoing.msg_id),
        )
        update(ctx.storage, identifier, account)
        ctx.logger.info(f"AgentIQ presentation {run['id']} {stage} dispatched")
        await ctx.send(DESTINATION[stage], outgoing, timeout=12)
        return


def verified_script(text):
    # Keep only plain, bounded speech. Reject financial figures outside the supplied
    # reported claim. The result remains a draft for review.
    text = text.strip()
    if not 35 <= len(text) <= 2200 or "://" in text or "115.8" not in text:
        return None
    allowed = set(re.findall(r"\d+(?:\.\d+)?", CLAIM))
    if set(re.findall(r"\d+(?:\.\d+)?", text)) - allowed:
        return None
    if re.search(
        r"\b(?:buy now|sell now|guaranteed|price target)\b", text, re.IGNORECASE
    ):
        return None
    return text


def receipt(ctx, sender, text, now=None):
    if sender not in DESTINATION.values():
        return False
    now = int(time.time()) if now is None else now
    for identifier, account in load(ctx.storage).items():
        run = account.get("presentation", {})
        stage = run.get("stage")
        if (
            run.get("status") != "waiting"
            or DESTINATION.get(stage) != sender
            or run["until"] < now
            or account["paused"]
        ):
            continue
        extra = decode(text, "agentiq.prepared") if stage == "judge" else None
        if run["session"] != str(ctx.session) and not (
            extra and extra["id"] == run["id"]
        ):
            continue
        if stage in ("patch", "repair"):
            error = read_patch(text, stage == "repair")
            if (
                error
                and stage == "patch"
                and error.startswith("Patchbay validation rejected")
            ):
                advance(
                    run,
                    "repair",
                    error + " Applying the approved aliases and revalidating.",
                )
            elif error:
                finish(account, run, now, "blocked", error)
            else:
                if stage == "repair":
                    add_job(
                        account,
                        f"schema:{run['id']}",
                        "Patchbay incident recovered. Approved aliases passed validation and the reviewer step resumed.",
                        now,
                    )
                advance(
                    run,
                    "fact",
                    "Patchbay returned the required fields with acceptable confidence.",
                )
        elif stage == "fact":
            if not re.search(
                r"^\s*(?:-\s*)?verdict\s*:\s*TRUE\s*(?:[.(]|$)",
                text.replace("*", ""),
                re.IGNORECASE | re.MULTILINE,
            ):
                finish(
                    account,
                    run,
                    now,
                    "blocked",
                    "Fact Checker did not confirm the sourced claim.",
                )
            else:
                run["fact_reply"] = text[:1600]
                advance(run, "writer", "Fact Checker confirmed the sourced claim.")
        elif stage == "writer":
            script = verified_script(text)
            if script is None:
                finish(
                    account,
                    run,
                    now,
                    "blocked",
                    "Pitch returned a script that failed the source and numeric checks.",
                )
            else:
                run["script"] = script
                advance(
                    run,
                    "judge",
                    "Pitch returned a draft that passed the numeric checks.",
                )
        elif extra and extra["id"] == run["id"] and extra["result"] == "saved":
            finish(
                account,
                run,
                now,
                "complete",
                "JudgeIQ saved the presentation and prepared your practice plan.",
            )
        elif (
            extra and extra["id"] == run["id"] and extra.get("result") == "link_invalid"
        ):
            finish(
                account,
                run,
                now,
                "blocked",
                "JudgeIQ rejected the preparation link. Reconnect it before starting a new run.",
            )
        else:
            return False
        update(ctx.storage, identifier, account)
        ctx.logger.info(
            f"AgentIQ presentation {run['id']} {stage} -> {run['stage']} {run['status']}"
        )
        return True
    return False
