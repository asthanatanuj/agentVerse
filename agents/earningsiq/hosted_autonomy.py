"""Phone and monitoring hooks for the existing hosted EarningsIQ chat."""

import asyncio
import re
import time
from secrets import token_urlsafe

from agentiq_collab import JUDGE, KEY_PATTERN, decode, message
from agentiq_notifications import add_job, command, load, tick, update
from hosted_monitor import command as watch
from hosted_monitor import make_monitor
from presentation_flow import process as presentation_tick
from presentation_flow import receipt as presentation_receipt
from presentation_flow import report_status
from presentation_flow import start as start_presentation

SCHEDULE = asyncio.Lock()


async def configure(body, account, now):
    normalized = body.lower().strip(" .!?")
    if normalized in ("presentation status", "cancel presentation"):
        if normalized.startswith("cancel") and account.get("presentation", {}).get(
            "status"
        ) in ("queued", "waiting"):
            account["presentation"]["status"] = "cancelled"
            return "Presentation workflow cancelled.", True
        return report_status(account), False
    if normalized in (
        "prepare me for an nvidia investment presentation and keep me updated",
        "start nvidia presentation demo",
    ):
        reply, changed = start_presentation(account, now, normalized.endswith("demo"))
        if changed:
            watch_status, _ = await watch("Watch NVDA", account, now)
            if watch_status:
                reply += " " + watch_status
        return reply, changed
    if match := re.fullmatch(
        r"link judgeiq (" + KEY_PATTERN + ")", body, re.IGNORECASE
    ):
        baseline = [event for event in account["jobs"] if event.startswith("filing:")]
        account["judgeiq"] = {"link": match[1], "sent": baseline, "pending": {}}
        return (
            "JudgeIQ linked. New public SEC filing facts can be sent for practice preparation.",
            True,
        )
    if body.lower() == "unlink judgeiq":
        account.pop("judgeiq", None)
        return "JudgeIQ handoffs disabled.", True
    if body.lower() == "send a collaboration test":
        link = account.get("judgeiq")
        if not link:
            return "Link JudgeIQ first.", False
        if max(link.get("test_at", 0), link.get("last_test", 0)) > now - 300:
            return "A collaboration test was already queued recently.", False
        link["test_at"] = now
        return "Synthetic collaboration check queued for the next interval.", True
    return await watch(body, account, now)


async def prepare(ctx):
    now = int(time.time())
    for identifier, account in load(ctx.storage).items():
        link = account.get("judgeiq")
        if not link or account["paused"]:
            continue
        test = link.pop("test_at", None)
        if test is not None:
            # Persist the cooldown separately from the queue marker.
            link["last_test"] = test
        event = next(
            (
                key
                for key in account["jobs"]
                if key.startswith("filing:") and key not in link["sent"]
            ),
            None,
        )
        if test is None and event is None:
            continue
        correlation = token_urlsafe(12)
        payload = {"kind": "agentiq.prepare", "id": correlation, "link": link["link"]}
        if test is not None:
            payload["test"] = True
        else:
            payload["ticker"] = event.split(":")[1]
            payload["source"] = account["jobs"][event]["message"].rsplit(" ", 1)[-1]
            link["sent"] = (link["sent"] + [event])[-30:]
        link["pending"] = {
            key: value for key, value in link["pending"].items() if now - value < 300
        }
        link["pending"][correlation] = now
        update(ctx.storage, identifier, account)
        await ctx.send(JUDGE, message(payload))
        ctx.logger.info(f"AgentIQ practice handoff {correlation} dispatched")
        # One handoff per interval puts a bound on external work.
        break


def receipt(ctx, sender, text):
    if presentation_receipt(ctx, sender, text):
        return True
    if sender != JUDGE:
        return False
    data = decode(text, "agentiq.prepared")
    if not data:
        return False
    for identifier, account in load(ctx.storage).items():
        link = account.get("judgeiq", {})
        pending = link.get("pending", {})
        if data["id"] not in pending:
            continue
        pending.pop(data["id"])
        result = data.get("result")
        if result in ("test_delivered", "saved", "link_invalid"):
            add_job(
                account,
                "collaboration:" + data["id"],
                "JudgeIQ handoff: " + result,
                int(time.time()),
                silent=True,
            )
            ctx.logger.info(f"AgentIQ practice handoff {data['id']} {result}")
        update(ctx.storage, identifier, account)
        break
    return True


async def handle(ctx, text):
    text = text.strip()
    if text.lower().startswith("@earningsiq "):
        text = text[len("@earningsiq ") :].strip()
    reply = await command(ctx.storage, "EarningsIQ", text, configure)
    if reply is None and (
        text.lower().startswith(("watch ", "alert me when ", "stop watching "))
        or text.lower().startswith(
            (
                "prepare me for an nvidia",
                "start nvidia presentation",
                "presentation status",
            )
        )
        or text.lower()
        in {"show my watchlist", "enable daily briefing", "show pending alerts"}
    ):
        return "Connect phone notifications, then append your private key using ` key YOUR_KEY`."
    return reply


async def cycle(ctx):
    if SCHEDULE.locked():
        return
    async with SCHEDULE:
        await tick(ctx.storage, "EarningsIQ", make_monitor())
        await prepare(ctx)


async def presentation_cycle(ctx):
    await presentation_tick(ctx)
