from agents.submitready.core import handle
from shared.chat_agent import build_agent

GREETING = ("I'm SubmitReady, a submission auditor. Send your GitHub repo, agent addresses, purchased integrations "
            "and demo video (JSON or plain text) and I'll return a pass/fail/unknown checklist with evidence and "
            "next steps. I check compliance and completeness, and never assume eligibility.")

agent = build_agent("submitready", "SUBMITREADY_SEED", 8004, handle, GREETING)

if __name__ == "__main__":
    agent.run()
