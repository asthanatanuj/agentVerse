import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from judge import Pitch, Verdict, evaluate

scoring = Protocol(name="JudgeIQ", version="1.0.0")
chat = Protocol(spec=chat_protocol_spec)


@scoring.on_message(model=Pitch, replies={Verdict})
async def score(ctx: Context, sender: str, msg: Pitch):
    await ctx.send(sender, await evaluate(msg))


async def rest(ctx: Context, msg: Pitch):
    return await evaluate(msg)


def render(result):
    if result.error:
        return result.error
    rows = [f"{result.mode} · {result.total}/100"]
    rows.extend(
        f"{k.title()} {v}/20 — {result.reasons[k]}" for k, v in result.scores.items()
    )
    rows.extend([result.feedback, result.question, result.audio_url, result.warning])
    return "\n\n".join(filter(None, rows))


@chat.on_message(model=ChatMessage)
async def receive(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    text = msg.text().strip()
    if not text and any(isinstance(item, EndSessionContent) for item in msg.content):
        return
    spoken = text.startswith("/speak ")
    text = text.removeprefix("/speak ").strip()
    if text:
        field, _, value = text.partition(" ")
        args = (
            {field[1:]: value.strip()}
            if field in ("/audio", "/video")
            else {"text": text}
        )
        reply = render(await evaluate(Pitch(**args, spoken=spoken)))
    else:
        reply = "Paste your pitch or send /audio or /video followed by a direct HTTPS link. Prefix with /speak for voice feedback."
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
    agent.on_rest_post("/judge", Pitch, Verdict)(rest)
    agent.include(scoring, publish_manifest=mailbox)
    agent.include(chat, publish_manifest=mailbox)

    print(f"JudgeIQ address {agent.address}", flush=True)
    agent.run()


if __name__ == "__main__":
    main()
