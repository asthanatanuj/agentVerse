# JudgeIQ · Practice a pitch

Run a rehearsal locally or call the Fetch.ai agent directly. Both use the same Python scoring, media, narration and budget code. Each process keeps its own private practice sessions. No registration or credits are needed for offline checks.

## Local launch

Use Python 3.12. From the repository root, install once.

```bash
cd JudgeIQ
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt pytest ruff
cp -n .env.example .env
```

For text only, run `python webapp.py`. Audio requires FFmpeg and ffprobe. On macOS, local transcription uses whisper.cpp's `whisper-cli` with a compatible English model, and local example speech uses the built-in `say`. If needed, install the tools with `brew install ffmpeg whisper-cpp`. Set JUDGEIQ_WHISPER_MODEL in the ignored .env to your own absolute path to a ggml model, or export it before startup. See [whisper.cpp models](https://github.com/ggml-org/whisper.cpp/tree/master/models).

```bash
source .venv/bin/activate
JUDGEIQ_LIVE_TESTS=0 JUDGEIQ_PRODUCTION=0 python webapp.py
```

Open [the local app](http://127.0.0.1:8018) in Chrome. Use this exact loopback host. JUDGEIQ_WEB_PORT changes the port. For a complete walkthrough see [the test report](TEST_REPORT.md).

**Offline is a rehearsal checklist.** It transcribes actual speech when configured. The estimates use 25 points per distinct matching keyword in offline.py, capped at 100. Pace loses one point per word/minute outside 120–160. New criterion IDs are unverified offline. The script moves problem sentences forward and removes duplicate sentences. It may stay unchanged. No automatic fallback runs on a live error.

## Practice and scoring

Choose a generic or custom rubric before submitting. Use 1–10 unique lowercase IDs starting with a letter, positive integer weights totaling 100 and a 10–180 second target. Check audio-only for criteria requiring sound. The preset assigns 25 to technical depth, 20 each to clarity and innovation, 15 to persuasion, and 10 each to delivery and coverage. It is a practice rubric. Three perspectives share one model request.

Choose **one** transcript up to 16,000 characters or recording up to 180 seconds and 10,000,000 bytes. Accepts single-track WAV, MP3, audio MP4/M4A, Ogg and WebM. URLs and video are disabled. Decoding to mono 16 kHz PCM gives duration from actual samples. Pace divides whitespace-delimited words by elapsed minutes. Filler counts approximate transcript matches for um, uh and erm. With **Show live transcript** enabled, the sidebar uses local Whisper to caption the microphone in four-second segments while you speak. Captions can lag or miss words, especially on a busy machine. Turn captions off before recording if you prefer. Preview chunks are processed on this Mac, incur no Runware charges and never feed into scoring. The submitted recording is evaluated separately, and in live mode Runware produces the evaluated transcript.

Scores use the rounded weighted mean over observed criteria. Missing evidence quotes make a mark unverified. Missing weight means provisional coverage. No observed weight means no total. Text never assesses delivery. Comparison requires identical rubric, modality, model, evaluator version and observed IDs, against the immediately preceding attempt. Reusing the same normalized input retrieves its original result. Each evaluation omits prior results.

Session history and synthetic MP3s live in process memory, expiring 30 minutes after the last new result or speech access, swept every minute. Delete session clears browser session results and rotates the tab's capability. Raw media uses temporary local files during decoding. Closing a tab does not instantly delete server history. Agent sessions expire separately. Live submissions go to Runware, whose retention may differ. Verify the transcript, all claims and any numbers before presenting. The prompt restricts claims and the validator rejects new numerical claims. Semantic fidelity still needs human review.

## Independent agent

In another terminal, from JudgeIQ with the same offline dependencies and environment, run the following.

```bash
source .venv/bin/activate
JUDGEIQ_MAILBOX=0 JUDGEIQ_LIVE_TESTS=0 JUDGEIQ_PRODUCTION=0 python agent.py
```

Use the printed address in a separate terminal, also in JudgeIQ. The local no-endpoint registration warning is expected. Set a stable private JUDGEIQ_SEED if you want a stable address. The port defaults to 8017.

```bash
source .venv/bin/activate
python client.py agent1YOURADDRESS --text "Students waste hours. We built a demo."
python client.py agent1YOURADDRESS --audio /path/to/practice.wav --example /tmp/judge-example.mp3
```

The client uses a signed Fetch.ai envelope and waits up to 205 seconds per stage. Choose an unused output filename. To compare across CLI calls, set a private JUDGEIQ_CLIENT_SEED in the client environment, distinct from the server seed, and reuse the same `--session UUID`. The default client creates a fresh sender identity. For another endpoint pass `--endpoint http://127.0.0.1:PORT/submit`. Local HTTP compatibility via POST /judge is offline only. The browser never needs an agent address.

**JudgeIQ 2.0.0** exposes Pitch → Verdict and GenerateExampleRequest → GenerateExampleResponse. Import the models from judge.py. See [integration examples](MARKETPLACE.md). AgentChatProtocol 0.3.0 acknowledges messages and accepts pasted pitches. Use the structured interface for audio and narration. Senders must reuse their identity and session for follow-ups. Large envelopes may exceed remote transport limits.

Browser routes use JSON on port 8018. GET /health is free. POST /evaluate accepts Pitch fields, POST /example-audio takes attempt_id and kind (example or comment), POST /history and /delete accept {}. Every POST requires an X-JudgeIQ header with the same secret, random UUIDv4 generated by the tab. Sessions are local capabilities, unsuitable for exposing the web server to the internet.

## Billing gate

**Keep both live flags off until authorized.** Never use production mode to test. Confirm the team's actual historical JudgeIQ charge, available funds, public voice, model access, pricing and supported input limits first. Verify the [Gemini request schema and rates](https://runware.ai/docs/models/google-gemini-3-1-flash-lite/schema.json), [Gemini limits](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite), [Fish speech schema and rates](https://runware.ai/docs/models/fish-audio-s3-pro/schema.json) and [Runware polling](https://runware.ai/docs/models-api/task-polling). If pricing, limits or billable types change, keep the switch off and revise ledger.py.

Configure server-only .env values. Restart after editing.

| Variable | Required value for an authorized live smoke test |
|---|---|
| RUNWARE_API_KEY | Server-side key for the verified account |
| JUDGEIQ_PRIOR_SPEND_USD | Confirmed cumulative spending **before** this ledger. Leave blank if unknown. Never change an established opening balance. |
| JUDGEIQ_PRICES_VERIFIED | 1 only after checking all rates, bounds and account availability |
| JUDGEIQ_PUBLIC_VOICE_ID | Verified 32-hex-character ID of a public Fish Audio voice |
| JUDGEIQ_LIVE_TESTS | 1 only for approved development calls |
| JUDGEIQ_PRODUCTION | 0 during testing. Separate future operational switch, mutually exclusive with live tests. |
| JUDGEIQ_REQUEST_LIMIT_USD | Defaults to 0.63. Lower ceilings can block analysis. |
| JUDGEIQ_MAX_ATTEMPTS | Defaults to 3 per session, operator range 1–10 |

The $20 lifetime allocation includes prior usage and the $1 development sublimit. SQLite serializes reservations across both local processes in .private/usage.sqlite. The opening balance, task IDs, request hashes, timestamps, status and charges persist after deleting a session. Never reset or duplicate this ledger. There are at most eight evaluation or uncached narration intents per session per minute and ten billable tasks per minute across the ledger. Only one reservation may be outstanding. The local ledger cannot cap an entire provider account or separate installations. Use provider-side limits where available and review dashboard usage.

- The analysis request uses google:gemini@3.1-flash-lite, a JSON schema, maxTokens 6000, usage and cost reporting. Audio is normalized locally to a 64 kbps MP3 data URI. A full 180 seconds is about 1.45 MB before encoding. The reservation uses 1,048,576 input tokens at the highest $0.50/M input rate plus 65,536 output tokens including reasoning at $1.50/M. This reserves $0.622592, even for a short clip. No tools or paid search.
- Explicit speech uses fishaudio:s3@pro at $0.00001605 per UTF-8 byte. A 3,000-byte script reserves $0.04815 and a 600-byte comment $0.00963. Only stored scripts and first fixes can be spoken. No voice cloning. Playback uses cached MP3s.
- Run `python ledger.py` to inspect charges and holds. An unknown cost, provider error or timeout locks further calls. With an authorized key, run `python reconcile.py TASK_UUID` to check an existing task once. This sends only getResponse. It updates the cost only on confirmed success. It does not restore missing content. For unresolved charges, stop and reconcile against the provider dashboard. Do not retry by opening another session.

## Verification and manual registration

Run `python -m pytest -q`, `ruff check *.py` and the browser command in TEST_REPORT.md. No CI or startup inference. No BAND, Finch or other external reviewer is enabled.

**After personal testing and separate team approval only**, follow the [Fetch.ai mailbox guide](https://uagents.fetch.ai/docs/agentverse/mailbox). Set a stable private JUDGEIQ_SEED and start with `JUDGEIQ_MAILBOX=1 JUDGEIQ_LIVE_TESTS=0 JUDGEIQ_PRODUCTION=0 python agent.py`. This opts into registration, inspector, agent details and protocol manifest publication. Use the printed inspector link, connect the mailbox, verify address and protocol digests, and keep the process running. Check ASI:One discovery and a separate sender's text and structured requests in offline mode. Confirm marketplace eligibility and listing terms manually. No listing command runs here.
