# AgentIQ demo

Use a private chat with EarningsIQ or JudgeIQ. Send **Connect phone notifications**, then **Connect phone privately**. Subscribe to the generated topic in the ntfy mobile app. Use the returned private access key to request a pairing challenge, confirm the phone code, and set your timezone. Example settings command: `Timezone America/Los_Angeles key YOUR_KEY`. Append the key to private commands, including `Send me a scheduled test notification key YOUR_KEY` and `Notification inbox key YOUR_KEY`. Quiet hours default to 22:00–07:00 UTC. Test delivery waits for a hosted scheduler tick and respects quiet hours. The ntfy topic carries generic messages. Detailed data stays in the private inbox.

**EarningsIQ.** Verify the existing calendar with **Upcoming earnings**. Set the hosted `SEC_USER_AGENT` secret to a project name and approved contact email before using `Watch NVDA and AAPL key YOUR_KEY`. Existing filings establish a baseline. Then use `Show my watchlist`, `Enable daily briefing`, and `Notification inbox` with the same key. The controlled filing test is synthetic. Filing source links are available in the inbox.

**JudgeIQ.** Use **Start practice** to record a pitch and retrieve its saved scorecard. In private coaching, try `My presentation is tomorrow key YOUR_KEY`, `Help me reach a score of 90 key YOUR_KEY`, and `Track practice results CODE key YOUR_KEY`. Tracking reads the existing scorecard for up to 24 hours and stores a minimal summary. Use `Remind me to practice key YOUR_KEY` to opt in. A fully assessed score at the target stops reminders. `Delete my coaching history key YOUR_KEY` removes the saved coaching state.

**Collaboration.** Use `Create preparation link key YOUR_JUDGEIQ_KEY` in JudgeIQ. In EarningsIQ, send `Link JudgeIQ LINK key YOUR_EARNINGSIQ_KEY`, then `Send a collaboration test key YOUR_EARNINGSIQ_KEY`. A scheduled handoff is acknowledged in the EarningsIQ inbox. New filing preparation only sends public filing references and requires the paired link. Patchbay validation and purchased-agent routes require separate verified access.

**Control.** Each phone account supports `Notification settings`, `Quiet hours 22-7`, `Pause notifications`, `Resume notifications`, `Unsubscribe notifications`, `Rotate notification topic` and `Delete notification account`. Append your private key. Unsubscribe cancels pending delivery. Human-visible phone receipt requires someone to verify the device.

**Recovery.** Before changes, use `avctl hosting pull -a ADDRESS -d PRIVATE_BACKUP`. Do not restore a previous budget or notification storage snapshot when reverting source. The tested rollbacks for this session are under the workspace's ignored `JudgeIQ/.private/mission` directory. Keep them private.

**Verified on Agentverse.** EarningsIQ and JudgeIQ compiled and answered AVCTL chat. ntfy accepted one independently scheduled synthetic push from each. The signed synthetic EarningsIQ-to-JudgeIQ handoff returned correlation `wxz_tnUbiiXcwBH1` in both hosted logs. Device display and SEC production polling remain unverified. Patchbay's public address resolves, but owner access is required to pull or update it.

## Three-minute presentation demo

**AgentIQ — AI that acts before you ask.** Presenters: Aditya, Tanuj and Chinamy.

1. Before the recording, pair the two phone accounts and link JudgeIQ as above. Set quiet hours appropriate for the demo. Keep account keys out of screen recordings.
2. In a private ASI:One chat with EarningsIQ send `Prepare me for an NVIDIA investment presentation and keep me updated. key YOUR_EARNINGSIQ_KEY`. The same ACP command works via AVCTL. This uses NVIDIA's published Q3 FY2027 historical result. SEC watching needs the hosted contact secret.
3. Leave the chat alone while the hosted interval runs. Show the phone's generic alert, then `Presentation status key YOUR_EARNINGSIQ_KEY` and `Notification inbox key YOUR_EARNINGSIQ_KEY`. The controlled test uses mismatched fields. EarningsIQ checks Patchbay's mapping report, applies only the approved aliases, and waits for Patchbay to validate the repaired output.
4. A complete run appears in JudgeIQ with `Show my presentation key YOUR_JUDGEIQ_KEY`. If the reviewer times out, show the blocked state and the verified schema recovery. Use an existing consented JudgeIQ recording to demonstrate coaching separately. Keep the two demonstrations distinct.

[Historical presentation source](https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-third-quarter-fiscal-2027/). The downstream reviewers are the marketplace Fact Checker and Pitch (`@coby-pitch`). Each receives one bounded request per run. Cocoa Critic stays outside the research workflow.

**Live rehearsal `1o2b10I7mgtTj_hO`.** One ACP request triggered the hosted scheduler. Patchbay returned a low-confidence revenue mapping. EarningsIQ rejected it, applied the approved aliases, and revalidated successfully against Patchbay. ntfy accepted the recovery alert. The purchased Fact Checker timed out and the workflow stopped without retrying. Pitch also timed out in its separate direct probe. A finished draft handoff is fixture-tested only. No Runware evaluation or new marketplace purchase occurred.
