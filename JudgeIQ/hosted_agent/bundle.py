"""Stage AVCTL source without copying any local secrets, recordings or databases."""

import shutil
import sys
from pathlib import Path


def stage(destination):
    here = Path(__file__).resolve().parent
    destination.mkdir(parents=True, exist_ok=True)
    config = destination / ".avctl" / "config.toml"
    if not config.exists():
        config.parent.mkdir(exist_ok=True)
        shutil.copy2(here / ".avctl" / "config.toml", config)
    for name in (
        "agent.py",
        "practice.py",
        "practice_coach.py",
        "pyproject.toml",
        "README.md",
    ):
        shutil.copy2(here / name, destination / name)
    for name in (
        "billing.py",
        "coaching.py",
        "judge.py",
        "offline.py",
        "runware.py",
        "scoring.py",
    ):
        shutil.copy2(here.parent / name, destination / name)
    for name in ("agentiq_notifications.py", "agentiq_collab.py"):
        shutil.copy2(here.parent.parent / "integrations" / name, destination / name)
    for name in ("ledger", "media"):
        shutil.copy2(here / f"hosted_{name}.py", destination / f"{name}.py")


if __name__ == "__main__":
    stage(Path(sys.argv[1]))
