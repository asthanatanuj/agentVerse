"""Agentverse entry point. The platform manages identity and network routing."""

import os
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from coaching import summary
from judge import (
    GenerateExampleRequest,
    GenerateExampleResponse,
    Pitch,
    Verdict,
    coaching_view,
    evaluate,
    generate,
    purge,
    sessions,
)
from ledger import active_storage

agent = Agent()
scoring = Protocol(name="JudgeIQ", version="2.0.0")
chat = Protocol(spec=chat_protocol_spec)


async def paid(ctx, handler, sender, message):
    token = active_storage.set(ctx.storage)
    try:
        result = await handler(message, sender)
        if result.error.startswith("Runware request failed"):
            ctx.logger.warning(result.error)
        return result
    finally:
        active_storage.reset(token)


@scoring.on_message(model=Pitch, replies={Verdict})
async def score(ctx: Context, sender: str, msg: Pitch):
    await ctx.send(sender, await paid(ctx, evaluate, sender, msg))


@scoring.on_message(model=GenerateExampleRequest, replies={GenerateExampleResponse})
async def speak(ctx: Context, sender: str, msg: GenerateExampleRequest):
    await ctx.send(sender, await paid(ctx, generate, sender, msg))


def render(verdict):
    if verdict.error:
        return verdict.error
    result = verdict.result
    total = verdict.total if verdict.total is not None else "Unverified"
    rows = [f"{verdict.mode} · {total}/100 · {result['assessed_weight_pct']}% assessed"]
    rows.extend(
        f"{mark['id'].title()} · {mark['score'] if mark['score'] is not None else 'Unverified'}\n{mark['feedback']}"
        for mark in result["criteria"]
    )
    rows.extend(result["follow_up_questions"])
    if result.get("coaching"):
        rows.append(summary(result["coaching"]))
    rows.append("Suggested script\n" + result["improved_script"])
    return "\n\n".join(rows)


def chat_session(ctx, sender, live):
    return str(uuid5(NAMESPACE_URL, sender + str(ctx.session) + str(live)))


async def chat_answer(ctx, sender, text, request_id):
    command = text.lower().strip("/ .!?")
    if command in {"results", "my results", "coaching results"}:
        candidates = [
            sessions.get((sender, chat_session(ctx, sender, live)))
            for live in (False, True)
        ]
        existing = [session for session in candidates if session and session.attempts]
        if not existing:
            return "No saved evaluation in this chat. Submit a pitch here to get a coaching plan."
        return summary(
            coaching_view(max(existing, key=lambda session: session.updated))
        )
    if command in {"practice", "start practice", "voice practice"}:
        public_url = os.getenv("JUDGEIQ_VERIFIED_PRACTICE_URL", "")
        site = urlsplit(public_url)
        if (
            site.scheme == "https"
            and site.hostname
            and not site.username
            and not site.password
        ):
            return f"[Open JudgeIQ voice practice]({public_url})"
        return "Use the JudgeIQ website to record and review a voice pitch. A public practice link has not been configured for this chat."
    prefixes = ("/review ", "runware review:")
    prefix = next((item for item in prefixes if text.lower().startswith(item)), "")
    if prefix:
        text = text[len(prefix) :].strip()
    if not text or text.startswith("/"):
        return "Send a pitch for a rehearsal checklist, or prefix it with Runware review: for paid coaching. Say results to read the existing plan."
    pitch = Pitch(
        text=text,
        session_id=chat_session(ctx, sender, bool(prefix)),
        request_id=request_id,
    )
    result = (
        await paid(ctx, evaluate, sender, pitch)
        if prefix
        else await evaluate(pitch, sender)
    )
    return render(result)


@chat.on_message(model=ChatMessage)
async def receive(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    text = msg.text().strip()
    if not text:
        return
    answer = await chat_answer(ctx, sender, text, str(msg.msg_id))
    await ctx.send(
        sender, ChatMessage(content=[TextContent(text=answer), EndSessionContent()])
    )


@chat.on_message(model=ChatAcknowledgement)
async def acknowledge(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


@agent.on_interval(period=60)
async def sweep(ctx: Context):
    purge()


agent.include(scoring, publish_manifest=True)
agent.include(chat, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
