"""Call JudgeIQ with a signed Fetch.ai envelope."""

import argparse
import asyncio

from uagents.communication import send_sync_message
from uagents.resolver import RulesBasedResolver

from judge import Pitch, Verdict


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("address")
    parser.add_argument("--text", default="")
    parser.add_argument("--audio", default="")
    parser.add_argument("--video", default="")
    parser.add_argument("--spoken", action="store_true")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8017/submit")
    args = parser.parse_args()
    pitch = Pitch(
        text=args.text, audio=args.audio, video=args.video, spoken=args.spoken
    )
    reply = await send_sync_message(
        args.address,
        pitch,
        response_type=Verdict,
        resolver=RulesBasedResolver({args.address: args.endpoint}),
        timeout=390,
    )
    if not isinstance(reply, Verdict):
        raise SystemExit("No verdict received. Check address and endpoint.")
    print(reply.model_dump_json())


if __name__ == "__main__":
    asyncio.run(main())
