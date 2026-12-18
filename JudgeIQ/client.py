"""Send a signed request directly to JudgeIQ, independent of the browser."""

import argparse
import asyncio
import base64
import os
from pathlib import Path
from uuid import uuid4

from uagents.communication import send_sync_message
from uagents.resolver import RulesBasedResolver
from uagents_core.identity import Identity

from judge import GenerateExampleRequest, GenerateExampleResponse, Pitch, Verdict


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("address")
    parser.add_argument("--text", default="")
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--session", default=str(uuid4()))
    parser.add_argument("--request", default=str(uuid4()))
    parser.add_argument(
        "--example", type=Path, help="Explicitly request narration and save MP3"
    )
    parser.add_argument("--endpoint", default="http://127.0.0.1:8017/submit")
    args = parser.parse_args()
    if args.example and args.example.exists():
        raise SystemExit("Choose an unused output file before requesting speech.")
    seed = os.getenv("JUDGEIQ_CLIENT_SEED")
    sender = Identity.from_seed(seed, 0) if seed else Identity.generate()
    resolver = RulesBasedResolver({args.address: args.endpoint})

    async def send(msg, expected):
        reply = await send_sync_message(
            args.address,
            msg,
            response_type=expected,
            sender=sender,
            resolver=resolver,
            timeout=205,
        )
        if not isinstance(reply, expected):
            raise SystemExit("No valid response. Check address and endpoint.")
        if reply.error:
            raise SystemExit(reply.error)
        return reply

    audio = ""
    if args.audio:
        if args.audio.stat().st_size > 10_000_000:
            raise SystemExit("File exceeds 10 MB")
        fmt = {".mp3": "mpeg", ".m4a": "mp4"}.get(
            args.audio.suffix.lower(), args.audio.suffix[1:].lower()
        )
        audio = (
            f"data:audio/{fmt};base64,"
            + base64.b64encode(args.audio.read_bytes()).decode()
        )
    result = await send(
        Pitch(
            text=args.text,
            audio=audio,
            session_id=args.session,
            request_id=args.request,
        ),
        Verdict,
    )
    print(result.model_dump_json())
    if args.example:
        response = await send(
            GenerateExampleRequest(
                session_id=args.session, attempt_id=result.attempt_id
            ),
            GenerateExampleResponse,
        )
        with args.example.open("xb") as file:
            file.write(base64.b64decode(response.audio.split(",")[1], validate=True))


if __name__ == "__main__":
    asyncio.run(main())
