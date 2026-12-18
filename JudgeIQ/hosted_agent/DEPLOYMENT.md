# JudgeIQ on Agentverse

The deployed agent address is `agent1qvayt3kxfewg2dkk8p5e5x4y3jwz4kxdr2edd0cwdf6z8sfc7kjlcj22c62`. Its Almanac handle is `@judgeiq`. Agentverse manages the identity. The local UI, local agent, and hosted runtime use separate practice sessions.

## Package and update

From JudgeIQ, stage an isolated directory. The staging script copies the shared scoring, protocol models, and Runware implementation. It replaces local media and SQLite adapters with Agentverse-compatible ones. The staging directory contains no keys, database, or recordings.

```bash
judgeiq_stage="$(mktemp -d)"
.venv/bin/python hosted_agent/bundle.py "$judgeiq_stage"
cd "$judgeiq_stage"
```

After setting the target address below, push only the named files to the existing deployment. Keep the same agent and platform storage. Updating a running agent interrupts its in-memory sessions. Avoid stopping during inference.

```bash
judgeiq_address=agent1qvayt3kxfewg2dkk8p5e5x4y3jwz4kxdr2edd0cwdf6z8sfc7kjlcj22c62
avctl hosting stop "$judgeiq_address"
avctl hosting push "$judgeiq_address" --file agent.py,billing.py,coaching.py,judge.py,ledger.py,media.py,offline.py,runware.py,scoring.py
avctl hosting start "$judgeiq_address"
avctl hosting status "$judgeiq_address"
avctl almanac resolve judgeiq
```

The deployed agent uses uAgents 0.26.1 and HTTPX 0.28.1, both listed by `avctl hosting package list`. Agentverse provides persistent storage and injects the key and voice ID as secrets. Use `avctl hosting secret set TARGET NAME --file -` to send secret values through standard input. Avoid shell arguments or committing secrets. As documented on the public profile, hosted audio uses a 16-bit mono WAV at 16 kHz up to 30 seconds. Local browser formats remain broader.

## Budget

The local SQLite ledger earmarks **$1.00 of the existing $20 lifetime allocation** for this single hosted agent. Do not duplicate its deployment with the same pool, reset either ledger, or overwrite the hosted storage key `judgeiq_budget_v1` with a blank budget. The platform ledger carries over across restarts and fails closed on pending or unknown charges. It assumes one hosted runtime managing this deployment. Ordinary ASI:One chat uses the free checklist; the explicit Runware review prefix and structured live requests use this hosted pool. Once the paid pool cannot cover the next reservation, the free checklist remains available.

The successful hosted smoke test cost **$0.001534**. This charge counts toward the shared **$1 development limit** and is included in the hosted $1 lifetime pool. The local test ledger had **$0.022533** before hosting. The combined test total was **$0.024067**. Failed hosting attempts were reconciled at zero using Runware task lookup and account usage. The hosted production scope was enabled only after the stopped runtime's test ledger was audited. The local test budget is available again after release of the temporary hold. To see the latest hosted task statuses, read the storage key with `avctl hosting storage get TARGET judgeiq_budget_v1 --json`. The AVCTL JSON envelope can contain a JSON-encoded value.

## Verification

- AVCTL compiled and started the hosted deployment.
- A separate AVCTL chat sender received both a free checklist review and a live Runware scorecard.
- Agentverse public search and Almanac resolved the handle and AgentChatProtocol 0.3.0.
- In the signed-in ASI:One web UI, mentioning `@judgeiq` routed a synthetic practice pitch to JudgeIQ. The visible reply was attributed to JudgeIQ and contained its free checklist.
- Hosted WAV intake and narration are available through the structured schema and were not exercised live on Agentverse in this deployment.
- Crewbase listing is a separate manual action.
