# JudgeIQ

A standalone Fetch.ai uAgent for hackathon pitch rehearsal. The local client sends a signed message directly to the agent. The optional browser page calls the same evaluator over loopback HTTP.

## Start locally

Use Python 3.12 from the repository root.

```bash
cd JudgeIQ
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt pytest
cp -n .env.example .env
python agent.py
```

For full scoring, media and speech, set **RUNWARE_API_KEY** in the ignored `.env` before startup. Restart after editing. Keep keys and seeds out of chat, source control and the HTML page. A promo code is not an API key.

With no key, text uses a **local keyword estimate**. Each category has two regex checks worth 10 points each. Use this only to exercise the transport and interface. Media requires Runware. Online errors never silently switch to keyword scores.

The default address changes on restart unless you set JUDGEIQ_SEED. The SDK warning about skipping registration is expected in local mode. Leave this process running. In a second terminal under JudgeIQ with the same environment activated, substitute the printed address.

```bash
python client.py agent1YOURADDRESS --text "Students lose hours finding tutors. Our app matches schedules. A pilot saved 30 minutes per booking."
curl -s http://127.0.0.1:8017/judge -H 'Content-Type: application/json' -d '{"text":"Our app matches students and tutors.","spoken":true}'
```

Open `index.html` in Chrome for the file picker and audio player. The page expects port 8017. If changing JUDGEIQ_PORT, supply `--endpoint http://127.0.0.1:PORT/submit` to the client and update the page's fetch URL.

## Contract

Import Pitch and Verdict from judge.py. In another uAgent, use `await ctx.send(address, Pitch(text=script, spoken=True))` and register a Verdict handler. The included client uses send_sync_message with a direct resolver for local calls.

| Pitch field | Accepted value |
| --- | --- |
| text | Up to 16,000 characters. Required unless a recording is present. |
| audio | Direct HTTPS URL or base64 data URI for MP3, WAV, MP4 audio or WebM |
| video | Direct HTTPS URL or base64 data URI for MP4, WebM or QuickTime |
| spoken | Boolean, defaults to false |

Include at most one recording. Use `--audio URL` or `--video URL` and optionally `--spoken`. Inline recordings are capped at 10 MB decoded. Prefer direct links for agent transport. Provider format, size and duration restrictions also apply. URLs are passed to Runware without local downloads. Use a short recording for the demo.

Verdict includes mode, total, scores, reasons, feedback, question, audio_url, warning and error. Each of problem, solution, innovation, execution and impact has an integer score from 0 to 20. JudgeIQ validates all five and sums them locally. A failed evaluation has a null total and a nonempty error. Failed speech preserves the written result. Generated audio links can expire.

## Runware

The [HTTP API](https://runware.ai/docs/models-api/introduction) takes bearer-authenticated task arrays at `https://api.runware.ai/v1`. The agent requests synchronous delivery and polls getResponse for processing tasks. Each stage has a 185-second deadline.

- [Gemini 3 Flash schema](https://runware.ai/docs/models/google-gemini-3-flash/schema.json) uses `google:gemini@3-flash` with textInference, messages and optional inputs.audios or inputs.videos. The model reviews the recording directly.
- [Fish Audio schema](https://runware.ai/docs/models/fish-audio-s2-1-pro/schema.json) uses `fishaudio:s2.1@pro` with audioInference and speech.text. The returned audioURL contains the spoken score, advice and question.

## Checks

Run `python -m pytest -q` in this directory. Tests use mocked Runware responses and a real local uAgent on an ephemeral port. No paid calls are needed. For a live check with a funded key, submit a short recording through the page, select spoken feedback, verify the mode reads Runware, check the five marks sum to the total and play the result. A 401 indicates an authentication issue. Check account limits for 429 responses.

## Agentverse marketplace

1. Configure a funded key with appropriate spend limits. Generate a private, stable seed locally with `python -c "import secrets; print(secrets.token_hex(32))"` and save it only in JUDGEIQ_SEED. Back it up securely.
2. When ready to register, set JUDGEIQ_MAILBOX=1 and restart. This enables the Agentverse mailbox, inspector, agent details and protocol manifest publication. Public requests can spend Runware credits. The demo has no per-user billing or rate limits.
3. Follow the [Fetch.ai mailbox guide](https://uagents.fetch.ai/docs/agentverse/mailbox) to connect the printed inspector link to your Agentverse account. Confirm the address matches. Keep the agent process online.
4. Use [MARKETPLACE.md](MARKETPLACE.md) as the listing. Verify discovery and send its example pitch from a separate chat. Check the scorecard and try a real recording URL before sharing the listing.
