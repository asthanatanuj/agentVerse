"""Exercise the actual loopback uAgents transport without registration or API charges."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx


def test_signed_request():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = dict(
        os.environ,
        JUDGEIQ_MAILBOX="0",
        JUDGEIQ_PRODUCTION="0",
        JUDGEIQ_LIVE_TESTS="0",
        RUNWARE_API_KEY="",
        JUDGEIQ_SEED="",
        JUDGEIQ_PORT=str(port),
    )
    root = Path(__file__).parent
    with subprocess.Popen(
        [sys.executable, "agent.py"],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    ) as agent:
        try:
            for _ in range(100):
                assert agent.poll() is None
                try:
                    response = httpx.post(
                        base + "/judge",
                        json={"text": "Teams waste hours."},
                        trust_env=False,
                    )
                    break
                except httpx.ConnectError:
                    time.sleep(0.1)
            else:
                raise AssertionError("Agent did not start")
            address = agent.stdout.readline().strip().split()[-1]
            output = subprocess.check_output(
                [
                    sys.executable,
                    "client.py",
                    address,
                    "--endpoint",
                    base + "/submit",
                    "--text",
                    "Teams waste hours.",
                ],
                cwd=root,
                env=env,
                timeout=15,
            )
            assert json.loads(output)["scores"] == response.json()["scores"]
            assert response.json()["total"] == 6
        finally:
            agent.terminate()
