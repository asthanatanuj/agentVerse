"""Environment-based configuration. Never hard-code keys or seeds."""
from __future__ import annotations

import os
from pathlib import Path

CACHE_DIR = Path(os.getenv("AGENTVERSE_CACHE_DIR", ".cache"))


def env(name: str, default: str | None = None) -> str | None:
    v = os.getenv(name)
    return v if v else default


def env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


# Runware budget caps in USD (plan: EarningsIQ $10, SubmitReady $10, JudgeIQ $20, reserve $10)
BUDGET_USD = {
    "earningsiq": env_float("BUDGET_EARNINGSIQ_USD", 10),
    "submitready": env_float("BUDGET_SUBMITREADY_USD", 10),
    "judgeiq": env_float("BUDGET_JUDGEIQ_USD", 20),
}
# Chat responses do not return a dollar cost in the documented shape, so also cap call counts.
MAX_CALLS = {
    "earningsiq": int(env_float("MAX_CALLS_EARNINGSIQ", 400)),
    "submitready": int(env_float("MAX_CALLS_SUBMITREADY", 400)),
    "judgeiq": int(env_float("MAX_CALLS_JUDGEIQ", 400)),
}

RUNWARE_BASE_URL = env("RUNWARE_BASE_URL", "https://api.runware.ai/v1")
# Verified on runware.ai/docs/models/anthropic-claude-sonnet-5-5 (2026-12-18)
RUNWARE_LLM_MODEL = env("RUNWARE_LLM_MODEL", "anthropic:claude@sonnet-5.5")
# Verified on runware.ai/docs/models/fish-audio-s3-pro
RUNWARE_TTS_MODEL = env("RUNWARE_TTS_MODEL", "fishaudio:s3@pro")
# Example model from runware.ai/docs; confirm in your account before relying on it
RUNWARE_IMAGE_MODEL = env("RUNWARE_IMAGE_MODEL", "bfl:flux@3-image-klein")
