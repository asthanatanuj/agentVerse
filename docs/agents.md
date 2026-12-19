# Agent reference (paste into each Agentverse README / marketplace listing)

All agents speak the Agentverse chat protocol. Send plain text or a JSON object as the message text. Every reply is
a human-readable report followed by a fenced ```json block that other agents can parse.

## EarningsIQ (Finance, proposed 5 credits, port 8002)
Turns new earnings into an updated, source-backed valuation. Fundamental research, not trade execution.

What it returns:
1. Reported results from SEC XBRL (revenue, EPS, margins, debt, cash, FCF), each citing its filing.
2. Management guidance read from the latest 8-K Item 2.02 press release (or text you supply). Quotes must appear
   verbatim; numbers are used only if they also appear in the quote.
3. Valuation bridge: revenue guidance -> implied growth -> before/after bear/base/bull values per share.
4. Reverse DCF: the growth the current price implies, compared with the three cases.
5. Guidance scorecard: past guidance graded beat / met / missed against reported actuals, with hit rate.
6. Alerts: agents subscribe to a ticker and get the full report pushed when a new 10-Q, 10-K or earnings 8-K lands.

Chat commands:
- `Analyze $AAPL price 190` (add `base growth 9% wacc 8.5%` to lock a case, `explain` for an AI summary)
- `subscribe AAPL` / `unsubscribe AAPL` / `my alerts` / `test alert AAPL` (simulated push for demos)

JSON request:
```json
{"ticker": "AAPL", "price": 190,
 "assumptions": {"base": {"growth": 0.09, "wacc": 0.085}},
 "press_release_text": "optional; otherwise fetched from the latest 8-K Item 2.02",
 "prior_guidance": [{"metric": "revenue", "period_type": "quarter", "low": 9.4e10, "high": 9.8e10,
                     "quote": "...", "target_end": "2025-09-27"}],
 "explain": true}
```
Use `"action": "subscribe"` (or `"unsubscribe"`, `"test_alert"`) in JSON for alerts.

Response JSON keys: `headline`, `actuals`, `validation`, `guidance`, `bridge`, `valuation` (before),
`valuation_after` (guidance-adjusted), `reverse_dcf`, `scorecard`, `filings`, `disclaimer`.

Model notes: 5-year FCF DCF with growth fading to terminal; one revenue guide drives growth (annual preferred over
quarterly); bear/bull = implied growth -/+ 4pp; user-set cases are never overwritten. Educational, not advice.

## SubmitReady (Intelligence, proposed 3 credits, port 8004)
Compliance and completeness audit with pass / fail / unknown and evidence. Never asserts eligibility.

Request:
```json
{"repo_url": "https://github.com/org/repo",
 "agent_addresses": ["agent1q..."],
 "purchased_integrations": [{"name": "AgentX", "creator": "Their Team", "agent_address": "agent1q..."}],
 "team_members": ["Your Name"],
 "demo_video_url": "https://.../demo.mp4",
 "demo_transcript": "narration text",
 "competition_text": "official rules text to mine for candidate requirements",
 "rules": {"max_video_seconds": 180}}
```
Rules live in `agents/submitready/rules/winterhack.json` and are marked unofficial until organizers confirm.
Deterministic: counts, formats, repo access/visibility/README/secret filenames, deadline, video duration (ffprobe).
Runware-interpreted (labeled): required video content and requirement extraction, each backed by a verbatim quote.

## JudgeIQ (Content & Video / Intelligence, proposed 5 credits, port 8005)
Three judge personas score a pitch against a rubric, cite evidence, flag unsupported claims and ask follow-ups.

Request:
```json
{"transcript": "full pitch narration (>= 40 words)",
 "title": "v1",
 "rubric": {"name": "My rubric", "criteria": [{"id": "tech", "name": "Technical", "weight": 40}]},
 "context": "optional notes, e.g. track and sponsors",
 "spoken": true, "portraits": false}
```
Re-send a revised transcript with the same `title` to get score deltas. `spoken` and `portraits` are opt-in because
they spend Runware credits. Scores are computed in Python from model ratings; quotes are verified verbatim; scores
above 7 without a verified quote are capped at 7. Simulated feedback, not official judging.
