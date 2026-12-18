"""Agentverse entry point. The platform manages identity and network routing."""

from uuid import NAMESPACE_URL, uuid5

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from judge import (
    GenerateExampleRequest,
    GenerateExampleResponse,
    Pitch,
    Verdict,
    evaluate,
    generate,
    purge,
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
    rows.append("Suggested script\n" + result["improved_script"])
    return "\n\n".join(rows)


@chat.on_message(model=ChatMessage)
async def receive(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    text = msg.text().strip()
    if not text:
        return
    prefixes = ("/review ", "runware review:")
    prefix = next((item for item in prefixes if text.lower().startswith(item)), "")
    use_runware = bool(prefix)
    if prefix:
        text = text[len(prefix) :].strip()
    if text and not text.startswith("/"):
        session_id = str(
            uuid5(NAMESPACE_URL, sender + str(ctx.session) + str(use_runware))
        )
        pitch = Pitch(text=text, session_id=session_id, request_id=str(msg.msg_id))
        result = (
            await paid(ctx, evaluate, sender, pitch)
            if use_runware
            else await evaluate(pitch, sender)
        )
        answer = render(result)
    else:
        answer = "Paste a pitch for the rehearsal checklist. Prefix it with Runware review: for paid coaching."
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
