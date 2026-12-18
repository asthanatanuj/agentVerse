# JudgeIQ pre-release check · 2026-12-18

**READY FOR MANUAL MARKETPLACE TEST** at the local offline stage. Live provider verification, external discovery and listing remain blocked. No mailbox registration, marketplace publication, purchases or deployment performed. Proposed listing price is 5 marketplace credits, subject to team approval.

## Completed checks

From JudgeIQ with Python 3.12 and the project environment activated, the baseline suite passed 19 tests before changes. The revised suite replaces obsolete fixed-score, URL and automatic speech expectations.

| Check | Observed result |
|---|---|
| `python -m pytest -q` | 45 passed. Includes signed loopback Fetch.ai delivery, chat acknowledgement, simulated provider success and failure, history isolation, validation, score changes, concurrency, billing and recovery. |
| `ruff check *.py`, `node --check app.js`, `uv pip check`, `git diff --check` | Passed |
| Official Runware OpenAPI comparison | Sample analysis and speech bodies passed local Draft 2020-12 validation against the two downloaded RequestBody schemas linked in README. No authenticated call. |
| Chrome synthetic rehearsal | Passed microphone capture with synthetic speech, local Whisper transcription, sidebar metrics, example playback twice with one narration request, second audio upload, comparison, refresh, 390 px layout, text separation, attempt limit, deletion and permission denial. |
| Signed local audio client | Generated a synthetic WAV using macOS say and FFmpeg. A separate client sent it to the agent, received a 4.853 s duration and 136 estimated WPM, then requested an MP3 that ffprobe measured at 4.545 s. |
| Local signed text client | The sample in MARKETPLACE.md returned 22/100 with 90% coverage. This is a checklist example, not a live model score. |

The browser check uses Chrome, macOS say, ffmpeg, ffprobe, whisper-cli and a compatible local model. Set JUDGEIQ_WHISPER_MODEL in the shell or .env. The test launches a separate offline-only server and removes its synthetic files.

```bash
uv run --no-project --with playwright --with-requirements requirements.txt python browser_check.py
```

## Personal walkthrough

1. Start the local app and agent using README.md. Confirm the Offline label. Open http://127.0.0.1:8018 in Chrome.
2. Set a target, adjust weights if desired, record a 20-second non-sensitive pitch and stop. Play it back, delete it and record again. Evaluate. Check the transcript against the original speech, evidence, duration, WPM, assessed weight and suggestions.
3. Check the proposed script for factual accuracy. Listen to improved pitch and replay. Use Record again to make a different pitch with the same rubric. Verify each change, including zero and negative values. Select the first attempt to see its original transcript.
4. Submit text only for attempt three. Check delivery is unverified and no cross-modality delta appears. Copy the report, refresh and delete the session. Test the independent signed client with the sample from README.md.
5. Only after live approval and billing preflight, restart in test mode. Use a fresh session with a short synthetic pitch, request one example and evaluate one revision. Check actual costs with `python ledger.py` after each task. Stop on any unknown cost. Do not repeat paid tasks for the agent demonstration.

## Spending and release gates

- New Runware spend **$0.00**. No billable API requests. The $1 development ceiling remains inside the cumulative $20 allocation. The previous balance was not confirmed, so available lifetime funds are unknown. No production ledger was initialized by offline tests. Test ledgers use isolated temporary files.
- Live Gemini audio ingestion, structured output, provider cost reporting, public Fish voice access, audio playback and revised live score are unverified. No funded key, verified public voice, previous spend or explicit live-test switch was supplied. The documented API accepts audio references and base64. Exact account limits and acceptance of inline MP3 data URIs still need live confirmation.
- Real microphone and personal review are pending. Automated Chrome used a synthetic microphone. Offline Whisper can misrecognize speech. Checklist scores and extractive rewrites are limited approximations.
- External Fetch.ai invocation, Agentverse registration, ASI:One discovery and organizer eligibility checks are pending. BAND and Finch remain unimplemented. No third-agent or sponsor claims. Keep publication disabled until personal testing and separate approval.

## Authorized Runware smoke test

The operator confirmed $0 in prior JudgeIQ spending. The live test used synthetic speech and the $1 development limit. Gemini transcribed both clips and returned valid scorecards. The two independent scores were 33 and 46. A same-session live comparison was unverified because the task details endpoint redacted the first review. Offline comparison tests still pass.

| Provider task | Actual charge |
|---|---:|
| First audio analysis | $0.001419 |
| First narration, settled after billing rounding | $0.005666 |
| Revised audio analysis | $0.001639 |
| Revised narration | $0.005746 |
| Total | $0.014470 |

Runware rounded the first speech charge up to the nearest microdollar. The ledger held it for review. The charge was matched to the original task and reconciled. Task details redacted the first audio. The revised pitch's narration returned a 24.566712-second MP3 and replay reused the cached output. The ledger now rounds speech reservations up to the next microdollar. The updated suite passed 46 tests.

Remaining development allowance after these tasks was $0.985530. Remaining lifetime allocation was $19.985530. Live personal testing and external discovery remain pending.
