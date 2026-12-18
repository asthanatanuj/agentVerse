"""Optional Chrome check using a synthetic microphone. Never enables provider access."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def check(base, clip):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            args=[
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={clip}",
            ],
        )
        page = browser.new_page(permissions=["microphone"])
        errors = []
        requests = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: requests.append(req.url))
        page.goto(base)

        def ready():
            page.wait_for_selector("#delete:enabled", timeout=135000)

        ready()
        assert "Offline" in page.inner_text("#mode")
        page.click("#record")
        page.wait_for_selector("#record.active")
        page.locator("#captionText").filter(has_text="mentors").wait_for(timeout=20000)
        assert page.locator("#record").inner_text() == "■ Stop"
        assert requests.count(base + "/evaluate") == 0
        page.click("#record")
        ready()
        page.click("#evaluate")
        ready()
        assert "Original transcript" in page.inner_text("#result"), page.inner_text(
            "#status"
        )
        assert "wpm" in page.inner_text("#metrics")
        for _ in range(2):
            page.click("text=Listen to improved pitch")
            ready()
            page.wait_for_timeout(600)
            assert (
                page.locator("#result audio").first.evaluate("el=>el.currentTime") > 0
            )
        assert requests.count(base + "/example-audio") == 1
        page.click("text=Record again")
        page.set_input_files("#file", str(clip))
        page.click("#evaluate")
        ready()
        assert "Change" in page.inner_text("#metrics")
        page.reload()
        ready()
        assert page.locator("#history button").count() == 2
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.click("#textMode")
        page.fill("#text", "Our pilot helps students.")
        page.click("#evaluate")
        ready()
        assert "Separate results" in page.inner_text("#metrics")
        assert page.locator("#evaluate").is_disabled()
        with page.expect_navigation():
            page.click("#delete")
        assert page.locator("#history button").count() == 0
        ready()
        page.context.clear_permissions()
        page.context.grant_permissions([])
        page.click("#record")
        page.get_by_text("Microphone permission denied", exact=False).wait_for()
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        subprocess.run(
            [
                "say",
                "-o",
                str(path / "test.aiff"),
                "Teams waste hours finding mentors. Our app pairs students with local mentors.",
            ],
            check=True,
        )
        clip = path / "test.wav"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path / "test.aiff"), str(clip)],
            check=True,
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(
            os.environ,
            JUDGEIQ_WEB_PORT=str(port),
            JUDGEIQ_MAX_ATTEMPTS="3",
            JUDGEIQ_LIVE_TESTS="0",
            JUDGEIQ_PRODUCTION="0",
            RUNWARE_API_KEY="",
        )
        with subprocess.Popen(
            [sys.executable, "webapp.py"], env=env, cwd=Path(__file__).parent
        ) as server:
            try:
                for _ in range(100):
                    with socket.socket() as conn:
                        if not conn.connect_ex(("127.0.0.1", port)):
                            break
                    time.sleep(0.1)
                check(f"http://127.0.0.1:{port}", clip)
                print("Chrome rehearsal passed")
            finally:
                server.terminate()
