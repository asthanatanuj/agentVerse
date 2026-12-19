import os

from agents.earningsiq.core import handle, poll
from shared.chat_agent import build_agent

GREETING = ("I'm EarningsIQ: I turn new earnings into an updated, source-backed valuation. Try `Analyze $AAPL price 190` "
            "(SEC-cited results, guidance-driven bear/base/bull, reverse DCF, guidance scorecard), `subscribe AAPL` to "
            "get pushed updates when new filings land, or send JSON for structured output. Educational only, not "
            "investment advice.")

agent = build_agent("earningsiq", "EARNINGSIQ_SEED", 8002, handle, GREETING, poll=poll,
                    poll_seconds=float(os.getenv("EARNINGSIQ_POLL_SECONDS", "600")))

if __name__ == "__main__":
    agent.run()
