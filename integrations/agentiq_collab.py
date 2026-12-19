"""ACP messages for consented, public-fact earnings practice handoffs."""

import json
import re
import time
from secrets import token_urlsafe
from urllib.parse import urlsplit

from agentiq_notifications import digest, load, update
from uagents_core.contrib.protocols.chat import (
    ChatMessage,
    EndSessionContent,
    TextContent,
)

EARNINGS = "agent1qd0uv6hhfjalsulxeygpkck8sff5c5krgcqk30ytku0g6mfw77ahu7u2j7w"
JUDGE = "agent1qvayt3kxfewg2dkk8p5e5x4y3jwz4kxdr2edd0cwdf6z8sfc7kjlcj22c62"
KEY_PATTERN = r"[A-Za-z0-9_-]{32}"
CORRELATION_PATTERN = r"[A-Za-z0-9_-]{16}"


def message(payload):
    return ChatMessage(
        content=[TextContent(text=json.dumps(payload)), EndSessionContent()]
    )


def decode(text, kind):
    if not text.startswith("{") or len(text) > 3500:
        return None
    try:
        data = json.loads(text)
        if data.get("kind") != kind or not re.fullmatch(
            CORRELATION_PATTERN, data.get("id", "")
        ):
            return None
        return data
    except (ValueError, TypeError, AttributeError, RecursionError):
        return None


def new_link(account, now):
    token = token_urlsafe(24)
    account["prep_link"] = {"digest": digest(token), "expires": now + 86400 * 7}
    return token


async def accept_practice(ctx, sender, text):
    if sender != EARNINGS:
        return False
    payload = decode(text, "agentiq.prepare")
    if not payload:
        return False
    correlation = payload["id"]
    token = payload.get("link", "")
    if not isinstance(token, str) or not re.fullmatch(KEY_PATTERN, token):
        return True
    now = int(time.time())
    key = digest(token)
    stored = load(ctx.storage)
    match = next(
        (
            (identifier, account)
            for identifier, account in stored.items()
            if account.get("prep_link", {}).get("digest") == key
            and account["prep_link"]["expires"] > now
            and account["verified"]
        ),
        None,
    )
    if match is None:
        result = "link_invalid"
    else:
        identifier, account = match
        if payload.get("test") is True:
            result = "test_delivered"
        else:
            ticker, source = payload.get("ticker", ""), payload.get("source", "")
            if (
                not isinstance(ticker, str)
                or not isinstance(source, str)
                or not re.fullmatch("[A-Z][A-Z0-9.-]{0,9}", ticker)
            ):
                return True
            url = urlsplit(source)
            script = payload.get("script", "")
            sec_reference = url.netloc == "www.sec.gov" and url.path.startswith(
                "/Archives/edgar/data/"
            )
            issuer_release = (
                ticker == "NVDA"
                and url.netloc == "nvidianews.nvidia.com"
                and url.path
                == "/news/nvidia-announces-financial-results-for-third-quarter-fiscal-2027/"
            )
            if url.scheme != "https" or not (sec_reference or issuer_release):
                return True
            if not isinstance(script, str) or len(script) > 2200 or "://" in script:
                return True
            previous = account.get("prep_material", {})
            if previous.get("id") != correlation:
                account["prep_material"] = {
                    "id": correlation,
                    "ticker": ticker,
                    "source": source,
                    "script": script,
                }
                update(ctx.storage, identifier, account)
            result = "saved"
    await ctx.send(
        sender,
        message({"kind": "agentiq.prepared", "id": correlation, "result": result}),
    )
    ctx.logger.info(f"AgentIQ practice handoff {correlation} {result}")
    return True
