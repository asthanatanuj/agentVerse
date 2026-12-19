"""uAgents chat-protocol wiring. Each agent supplies handler(text) or handler(text, sender)."""
from __future__ import annotations

import inspect
import os
from datetime import datetime, timezone
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)


def _reply(text: str, end: bool = True) -> ChatMessage:
    content = [TextContent(type="text", text=text)]
    if end:
        content.append(EndSessionContent(type="end-session"))
    return ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(), content=content)


def build_agent(name: str, seed_env: str, port: int, handler, greeting: str, poll=None,
                poll_seconds: float = 600) -> Agent:
    """`poll()` (optional) runs every poll_seconds and returns [(address, text)] to push as chat messages."""
    seed = os.getenv(seed_env)
    if not seed:
        # Dev fallback only. Set the seed env var in production so the agent address is stable and private.
        seed = f"{name}-DEV-ONLY-seed"
    import asyncio
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    agent = Agent(name=name, seed=seed, port=port, mailbox=True, loop=loop)
    proto = Protocol(spec=chat_protocol_spec)
    takes_sender = len(inspect.signature(handler).parameters) >= 2

    @proto.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(sender, ChatAcknowledgement(timestamp=datetime.now(timezone.utc),
                                                   acknowledged_msg_id=msg.msg_id))
        text = ""
        for item in msg.content:
            if isinstance(item, StartSessionContent):
                await ctx.send(sender, _reply(greeting, end=False))
            elif isinstance(item, TextContent):
                text += item.text + "\n"
        text = text.strip()
        if not text:
            return
        try:
            import asyncio
            fn = (lambda: handler(text, sender)) if takes_sender else (lambda: handler(text))
            out = await asyncio.get_running_loop().run_in_executor(None, fn)  # handlers do blocking HTTP
        except Exception as e:
            ctx.logger.exception("handler failed")
            out = f"Sorry, something went wrong: {type(e).__name__}: {e}"
        await ctx.send(sender, _reply(out))

    @proto.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        ctx.logger.info(f"ack from {sender}")

    if poll is not None:
        @agent.on_interval(period=poll_seconds)
        async def _poll(ctx: Context):
            import asyncio
            try:
                msgs = await asyncio.get_running_loop().run_in_executor(None, poll)
            except Exception:
                ctx.logger.exception("poll failed")
                return
            for addr, text in msgs:
                await ctx.send(addr, _reply(text))
                ctx.logger.info(f"pushed alert to {addr}")

    agent.include(proto, publish_manifest=True)
    return agent
