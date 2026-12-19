"""Agentverse entry point. The platform manages identity and network routing."""

import re
from uuid import NAMESPACE_URL, uuid5

from agentiq_collab import accept_practice
from agentiq_notifications import command as notification_command
from agentiq_notifications import tick as notification_tick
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
    update_coaching,
)
from ledger import Blocked, active_storage
from practice import bridge, request, scorecard
from practice_coach import coach_command, remind
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

agent = Agent()
scoring = Protocol(name="JudgeIQ", version="2.1.0")
chat = Protocol(spec=chat_protocol_spec)

EMOJIS = re.compile(
    "["
    "\U0001f000-\U0001faff"
    "\U00002600-\U000027bf"
    "\U00002b00-\U00002bff"
    "\ufe0f\u200d\u20e3"
    "]"
)
MENTIONS = re.compile(r"(?<![\w@])@[A-Za-z0-9_]+")


def normalize(text):
    """Strip emojis, @mentions and stray spacing so starter prompts route cleanly."""
    text = MENTIONS.sub(" ", text)
    text = EMOJIS.sub(" ", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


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
    script = result["improved_script"].strip()
    for heading in ("suggested script", "improved pitch", "revised script"):
        if script.lower().startswith(heading):
            remainder = script[len(heading) :]
            if remainder.startswith((":", "\n")):
                script = remainder.lstrip(":\n ")
                break
    rows.append("Suggested script\n" + script)
    return "\n\n".join(rows)


def chat_session(ctx, sender, live):
    return str(uuid5(NAMESPACE_URL, sender + str(ctx.session) + str(live)))


ABOUT = (
    "I am JudgeIQ, an autonomous AI pitch coach for hackathon teams and founders.\n\n"
    "**What I do**\n"
    "- Score pitches on a weighted rubric: technical depth 25%, clarity and storytelling 20%, "
    "innovation 20%, persuasiveness 15%, delivery and pacing 10%, rubric coverage 10%\n"
    "- Give personalized feedback with verbatim evidence, an improved speakable script and "
    "judge-style follow-up questions\n"
    "- Track progress across attempts with adaptive exercises on your weakest criterion\n"
    "- Chase a target score you set (default 85)\n\n"
    "**Try one of these**\n"
    "- 🎤 **Start my pitch practice** — private recording link, valid 15 minutes\n"
    "- 🏆 **Prepare me for hackathon judging** — judging-focused prep plan\n"
    "- 📊 **Show my latest score and feedback** — your current standing\n"
    "- 🎯 **Help me achieve a score of 90** — set a goal and get a plan\n\n"
    "**Two ways to practice**\n"
    "- Voice: start pitch practice, record on the private site, then send `results <code>` here\n"
    "- Text: send **Review text:** followed by your pitch"
)

JUDGING_PREP = (
    "🏆 Here is your hackathon judging prep plan.\n\n"
    "**What judges reward** — the default rubric mirrors a typical scorecard:\n"
    "- Technical depth and implementation · 25%\n"
    "- Clarity and storytelling · 20%\n"
    "- Innovation · 20%\n"
    "- Persuasiveness and value · 15%\n"
    "- Delivery and pacing · 10%\n"
    "- Rubric coverage · 10%\n\n"
    "**Your prep loop**\n"
    "1. Say **🎤 Start my pitch practice** — I generate a private recording link (valid 15 minutes).\n"
    "2. Record your 2–3 minute pitch there; it is scored immediately with verbatim evidence.\n"
    "3. Send `results <code>` here for the scorecard, the improved script and one targeted exercise.\n"
    "4. Rehearse the exercise, record again, and I track the score delta for you.\n\n"
    "No recording handy? Send **Review text:** followed by your pitch for instant text scoring "
    "(delivery stays unverified without audio). Want a bar to clear? Say "
    "**🎯 Help me achieve a score of 90**."
)

RESULTS_COMMANDS = {
    "results",
    "my results",
    "coaching results",
    "show my results",
    "show my latest score and feedback",
    "show my latest score",
    "show my score",
    "show my scores",
    "show my score and feedback",
    "show latest score and feedback",
    "latest score",
    "my score",
    "my scores",
    "score and feedback",
}

ABOUT_COMMANDS = {
    "what can you do",
    "help",
    "who are you",
    "what are you",
    "what do you do",
    "your purpose",
    "capabilities",
    "how does this work",
    "how does scoring work",
}

JUDGING_COMMANDS = {
    "prepare me for hackathon judging",
    "prepare me for judging",
    "prepare for hackathon judging",
    "prepare for judging",
    "hackathon judging",
    "judge prep",
    "judging prep",
    "hackathon prep",
    "prepare me for a hackathon",
}

GOAL_REQUEST = re.compile(
    r"help me (?:achieve|reach|hit)(?: a(?: score of)?)? ?(\d{1,3})?"
    r"|help me get a score of (\d{1,3})"
    r"|set (?:my )?(?:target|goal)(?: score)? to (\d{1,3})"
)

FOLLOW_UPS = (
    (
        ("record", "microphone", "practice link", "my link", "voice", "audio"),
        (
            "Recording happens on your private practice page. Say **Start my pitch practice** and I "
            "will generate a fresh link (valid 15 minutes). Record your pitch there, then send "
            "`results <code>` here to pull the scorecard into this chat."
        ),
    ),
    (
        ("rubric", "criteri", "weight", "scoring", "score work", "judged", "grading"),
        (
            "Every pitch is scored on a weighted rubric: technical depth 25%, clarity and storytelling "
            "20%, innovation 20%, persuasiveness 15%, delivery and pacing 10%, coverage 10%. Each "
            "criterion gets 0–100 with verbatim evidence; anything unobservable (delivery on a "
            "text-only submission, for example) stays unverified. The total is the weighted average "
            "of assessed criteria."
        ),
    ),
    (
        ("result", "scorecard", "code"),
        (
            "Scores reach you two ways: paste a pitch with **Review text:** for instant chat scoring, "
            "or record via the practice link and send `results <code>` — the code is shown when the "
            "link is created. Each practice session keeps its own scorecard, and you can refresh it "
            "any time with the same code."
        ),
    ),
    (
        ("improve", "better", "higher", "increase", "raise", "progress", "weak"),
        (
            "After every attempt I rank your criteria by weighted gap and assign one concrete exercise "
            "on the weakest. Apply the fix, resubmit, and I report the delta against your previous "
            "attempt. You can also set an explicit bar — say **Help me achieve a score of 90**."
        ),
    ),
    (
        ("cost", "price", "pay", "spend", "charge", "credit", "expensive", "free"),
        (
            "Attempt counts per session are capped to keep costs controlled, and every scorecard shows "
            "which engine produced it (the paid model or the free checklist estimate). Opening a "
            "practice link is free."
        ),
    ),
    (
        ("long", "duration", "minutes", "seconds", "time limit"),
        (
            "The default target length is 180 seconds — aim for 2–3 minutes. The practice recorder "
            "tracks timing for you, and your scorecard reports words per minute with pacing advice."
        ),
    ),
)


def follow_up(command):
    for keys, answer in FOLLOW_UPS:
        if any(key in command for key in keys):
            return answer
    return None


def fallback(ctx, sender):
    candidates = [
        sessions.get((sender, chat_session(ctx, sender, live)))
        for live in (False, True)
    ]
    active = [session for session in candidates if session and session.attempts]
    if active:
        standing = summary(coaching_view(max(active, key=lambda s: s.updated)))
        return (
            "I did not quite catch that — here is where you stand:\n\n"
            + standing
            + "\n\nSend **Review text:** with a new pitch, say **Start my pitch practice** for a "
            "recording link, or ask me about scoring, results or your target."
        )
    return (
        "I did not quite catch that. I score pitches and coach you toward a target score.\n\n"
        "You can say:\n"
        "- 🎤 **Start my pitch practice** — private recording link\n"
        "- 📝 **Review text:** <your pitch> — instant scoring\n"
        "- 🎯 **Help me achieve a score of 90** — set a goal\n"
        "- 💡 **What can you do?** — full walkthrough"
    )


async def chat_answer(ctx, sender, text, request_id):
    command = text.lower().strip("/ .!?")
    if (
        command in RESULTS_COMMANDS
        or "my score" in command
        or "my result" in command
        or "latest score" in command
    ):
        candidates = [
            sessions.get((sender, chat_session(ctx, sender, live)))
            for live in (False, True)
        ]
        existing = [session for session in candidates if session and session.attempts]
        if not existing:
            return (
                "No saved evaluation in this chat yet. Send **Review text:** with your pitch for "
                "an instant scorecard, or say **Start my pitch practice**, record on the private "
                "link, then send `results <code>` here."
            )
        return summary(
            coaching_view(max(existing, key=lambda session: session.updated))
        )
    if command in ABOUT_COMMANDS:
        return ABOUT
    if command in JUDGING_COMMANDS or "hackathon judg" in command:
        return JUDGING_PREP
    prefixes = ("/review ", "runware review:", "review text:")
    prefix = next((item for item in prefixes if text.lower().startswith(item)), "")
    if prefix:
        body = text[len(prefix) :].strip()
        if not body:
            return (
                "Paste your pitch right after **Review text:** — for example: Review text: We "
                "built a tool that cuts invoice processing from hours to minutes."
            )
        pitch = Pitch(
            text=body, session_id=chat_session(ctx, sender, True), request_id=request_id
        )
        result = await paid(ctx, evaluate, sender, pitch)
        return render(result)
    match = GOAL_REQUEST.search(command)
    if match:
        raw = match.group(1) or match.group(2) or match.group(3)
        if raw is None:
            target = 90
        else:
            target = int(raw)
            if not 1 <= target <= 100:
                return (
                    "Pick a target between 1 and 100 — for example "
                    "**Help me achieve a score of 90**."
                )
        try:
            plan = await update_coaching(
                sender, chat_session(ctx, sender, True), {"goal": target}
            )
        except Blocked as exc:
            return str(exc)
        return (
            f"🎯 **Goal set: {target}/100.** Every pitch you submit in this chat now tracks "
            f"toward it.\n\n{summary(plan)}\n\nNext step: say **Start my pitch practice** for a "
            "private recording link, or send **Review text:** with your pitch."
        )
    reply = follow_up(command)
    if reply:
        return reply
    return fallback(ctx, sender)


@chat.on_message(model=ChatMessage)
async def receive(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    if await accept_practice(ctx, sender, msg.text()):
        return
    text = normalize(msg.text())
    if not text:
        return

    async def personal_command(body, account, now):
        return await coach_command(body, account, now, sender)

    private_reply = await notification_command(
        ctx.storage, "JudgeIQ", text, personal_command
    )
    if private_reply is not None:
        await ctx.send(
            sender,
            ChatMessage(content=[TextContent(text=private_reply), EndSessionContent()]),
        )
        return
    action, code = request(text)
    card = None
    if action:
        outcome, error = await bridge(action, sender, code)
        if error:
            answer = error
            if action == "create":
                answer += (
                    "\n\nIn the meantime, send **Review text:** followed by your pitch for "
                    "instant text scoring."
                )
        elif action == "create":
            answer = (
                "🎤 **Your private practice session is ready.**\n\n"
                f"[Open private voice practice]({outcome['url']})\n\n"
                "1. Open the link within 15 minutes and keep it private.\n"
                "2. Record your pitch there — it is scored on the spot.\n"
                f"3. Send `results {outcome['code']}` here to pull the full scorecard, your "
                "improved script and the next exercise into this chat."
            )
        elif not outcome["attempts"]:
            answer = (
                "No completed attempts yet. Record and evaluate your pitch on the website first, "
                "then send `results <code>` here."
            )
        else:
            answer, card = scorecard(outcome, code)
    else:
        answer = await chat_answer(ctx, sender, text, str(msg.msg_id))
    content = [TextContent(text=answer)]
    if card:
        content.append(card)
    content.append(EndSessionContent())
    await ctx.send(sender, ChatMessage(content=content))


@chat.on_message(model=ChatAcknowledgement)
async def acknowledge(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


@agent.on_interval(period=60)
async def sweep(ctx: Context):
    purge()
    await notification_tick(ctx.storage, "JudgeIQ", remind)


agent.include(scoring, publish_manifest=True)
agent.include(chat, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
