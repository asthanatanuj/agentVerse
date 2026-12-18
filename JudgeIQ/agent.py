import os
import secrets
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from dotenv import load_dotenv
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
from ledger import mode

scoring = Protocol(name="JudgeIQ", version="2.0.0")
chat = Protocol(spec=chat_protocol_spec)


@scoring.on_message(model=Pitch, replies={Verdict})
async def score(ctx: Context, sender: str, msg: Pitch):
    await ctx.send(sender, await evaluate(msg, sender))


@scoring.on_message(model=GenerateExampleRequest, replies={GenerateExampleResponse})
async def speak(ctx: Context, sender: str, msg: GenerateExampleRequest):
    await ctx.send(sender, await generate(msg, sender))


async def rest(ctx: Context, msg: Pitch):
    return await evaluate(msg)


def render(result):
    if result.error:
        return result.error
    r = result.result
    rows = [
        f"{result.mode} · simulated {result.total if result.total is not None else 'unverified'}/100 · {r['assessed_weight_pct']}% assessed"
    ]
    rows.extend(
        f"{m['id']} {m['score'] if m['score'] is not None else 'unverified'} — {m['feedback']}"
        for m in r["criteria"]
    )
    rows.extend(r["follow_up_questions"])
    rows.append("Suggested script · " + r["improved_script"])
    return "\n\n".join(rows)


@chat.on_message(model=ChatMessage)
async def receive(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    text = msg.text().strip()
    if not text and any(isinstance(item, EndSessionContent) for item in msg.content):
        return
    if text and not text.startswith(("/audio", "/video", "/speak")):
        sid = str(uuid5(NAMESPACE_URL, sender + str(ctx.session)))
        reply = render(
            await evaluate(
                Pitch(text=text, session_id=sid, request_id=str(msg.msg_id)), sender
            )
        )
    else:
        reply = "Paste a pitch for simulated coaching. For a recording or narration use the structured Pitch or GenerateExampleRequest protocol. External URLs are disabled."
    await ctx.send(
        sender, ChatMessage(content=[TextContent(text=reply), EndSessionContent()])
    )


@chat.on_message(model=ChatAcknowledgement)
async def acknowledge(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


def main():
    load_dotenv(Path(__file__).with_name(".env"))
    mailbox = os.getenv("JUDGEIQ_MAILBOX") == "1"
    seed = os.getenv("JUDGEIQ_SEED")
    if mailbox and not seed:
        raise RuntimeError("Set a stable private JUDGEIQ_SEED before enabling mailbox.")

    agent = Agent(
        name="JudgeIQ",
        seed=seed or secrets.token_hex(32),
        host="127.0.0.1",
        port=int(os.getenv("JUDGEIQ_PORT", "8017")),
        mailbox=mailbox,
        publish_agent_details=mailbox,
        readme_path=str(Path(__file__).with_name("MARKETPLACE.md"))
        if mailbox
        else None,
        enable_agent_inspector=mailbox,
        report_events=False,
        mark_inactive_on_shutdown=mailbox,
    )
    if mode() == "offline":
        agent.on_rest_post("/judge", Pitch, Verdict)(rest)

    @agent.on_interval(period=60)
    async def sweep(ctx: Context):
        purge()

    agent.include(scoring, publish_manifest=mailbox)
    agent.include(chat, publish_manifest=mailbox)

    print(f"JudgeIQ address {agent.address}", flush=True)
    agent.run()


if __name__ == "__main__":
    main()
