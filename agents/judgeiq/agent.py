from agents.judgeiq.core import handle
from shared.chat_agent import build_agent

GREETING = ("I'm JudgeIQ, an AI mock judging panel. Send your pitch transcript (or JSON with a rubric, "
            '"spoken":true for voiced feedback) and three judge personas will score it against your rubric, cite '
            "evidence, flag unsupported claims and ask hard questions. Resend a revised pitch with the same title "
            "to see score changes. Simulated feedback, not official judging.")

agent = build_agent("judgeiq", "JUDGEIQ_SEED", 8005, handle, GREETING)

if __name__ == "__main__":
    agent.run()
