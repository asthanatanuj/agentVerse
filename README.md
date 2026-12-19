# agentVerse: EarningsIQ, SubmitReady, JudgeIQ

Three independently discoverable Fetch.ai uAgents sharing one Runware client. See `docs/agents.md` for inputs/outputs.

```
agents/{earningsiq,submitready,judgeiq}/   core.py (logic) + agent.py (uAgent chat wrapper)
integrations/   runware_client.py  sec_client.py  glasser_client.py  github_client.py
shared/         config.py  schemas.py  usage_tracker.py  chat_agent.py
tests/          40 offline tests incl. real-data cross-check vs published releases
ui/             server.py (stdlib, no extra deps) + index.html
```

## EarningsIQ web UI (quick start)
- **Mac/Linux:** `./start.sh`   **Windows:** double-click `start.bat`
- It creates a virtual environment, installs requirements, and opens http://127.0.0.1:8080
- Click **NVDA · offline** or **AAPL · offline** to demo with real SEC figures and no internet.
- For live data, put your name and email in `SEC_USER_AGENT` in `.env` (SEC requires it), untick Offline demo and enter any ticker.
- Add `RUNWARE_API_KEY` to extract guidance from press releases and get AI explanations.
- Accuracy cross-check against Apple's and NVIDIA's releases: `docs/accuracy.md` (tests: `tests/test_crosscheck_real_data.py`).

## Run (agents)
```
pip install -r requirements.txt
cp .env.example .env      # seeds, RUNWARE_API_KEY, SEC_USER_AGENT
pytest -q
./run_all.sh              # ports 8002, 8004, 8005
```
Without `RUNWARE_API_KEY` the deterministic parts still work and AI parts say "unavailable" (no fabricated scores).

## Register on Agentverse (your account; ~5 min each)
1. Run an agent, open the Agent inspector link in its log, **Connect -> Mailbox**.
2. In Agentverse -> agent -> Overview: paste the matching section of `docs/agents.md` as the README, add a description and tags.
3. Confirm **Active**, chat with it, then search for it via ASI:One to verify discoverability.
4. Keep processes running through judging (tmux or `./run_all.sh`).

## Status: built vs verified
| Item | State |
|---|---|
| EarningsIQ bridge, reverse DCF, scorecard, alerts/polling | Unit-tested offline |
| Deterministic logic (valuation math, weighted scoring, rule checks, quote verification, budget caps) | Unit-tested |
| Runware chat + Fish Audio TTS request shapes | Match current docs (checked 2026-12-18); **never called against your account** |
| Runware image-input, audio/video/PDF understanding, speech-to-text | **Not implemented/unverified**: no documented API format found; JudgeIQ and SubmitReady take transcripts |
| Image model default (`bfl:flux@3-image-klein`) | From docs example; confirm in your account |
| SEC 8-K press-release fetch (index.json + EX-99) | Written to EDGAR's layout; never run live |
| SEC, GitHub, Agentverse Almanac calls | Never run live (sandbox blocked); Almanac endpoint is from memory and failures map to `unknown` |
| Glasser | Disabled stub; no docs available, no endpoints assumed |
| Agentverse registration, marketplace listing, purchases | Needs your logins |

## Before submitting
- Confirm with organizers: track limits and prize stacking, number of purchased creations (2 vs 3), video length/content rules, and update `agents/submitready/rules/winterhack.json`.
- Set voice IDs (`JUDGE_VOICE_*`) from the Fish Audio library if you want distinct judge voices.
- Do one live smoke test per agent first (e.g. `Analyze $AAPL`); budget caps are in `.env`.
- Never commit `.env` or seeds (`.gitignore` covers `.env`).
- Plan's branches (`feature/earningsiq`, etc.) and pushing to asthanatanuj/agentVerse: I had no repo access from here, so this is a standalone tree laid out to drop in.
