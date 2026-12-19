"""EarningsIQ web UI: a local server with no extra dependencies.

    python -m ui.server          # then open http://127.0.0.1:8080

Live mode calls SEC EDGAR (and Runware if RUNWARE_API_KEY is set). Offline demo mode uses the real SEC
snapshots in agents/earningsiq/snapshots/ and needs no network.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_dotenv(path: Path = ROOT / ".env"):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip() and not os.getenv(k.strip()):
                os.environ[k.strip()] = v.strip().strip('"').strip("'")


load_dotenv()

from agents.earningsiq import core, snapshot  # noqa: E402
from integrations.runware_client import RunwareClient  # noqa: E402
from ui.calendar import upcoming  # noqa: E402

INDEX = Path(__file__).parent / "index.html"


def status() -> dict:
    ua = os.getenv("SEC_USER_AGENT", "")
    return {"runware": RunwareClient("earningsiq").available(),
            "sec_user_agent_set": bool(ua) and "example.com" not in ua,
            "snapshots": snapshot.available()}


def run_analysis(req: dict) -> dict:
    ticker = str(req.get("ticker", "")).upper().strip().lstrip("$")
    if not ticker:
        raise ValueError("Enter a ticker.")
    kw = dict(overrides=req.get("assumptions") or None, price=req.get("price") or None,
              press_text=(req.get("press_release_text") or "").strip() or None,
              want_explain=bool(req.get("explain")), prior_guidance=req.get("prior_guidance") or None)
    if req.get("demo"):
        if ticker not in snapshot.available():
            raise ValueError(f"No offline snapshot for {ticker}. Available: {', '.join(snapshot.available())}.")
        kw.update(sec=snapshot.SnapshotSec(ticker), client=snapshot.SnapshotClient(ticker))
    data = core.analyze_ticker(ticker, **kw)
    data["mode"] = "offline snapshot (real SEC figures retrieved 2026-12-18)" if req.get("demo") else "live SEC EDGAR"
    return {"data": data, "markdown": core.render(data)}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, default=str).encode(), "application/json")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/calendar":
            self._json(200, upcoming())
        elif path == "/api/status":
            self._json(200, status())
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if urlsplit(self.path).path != "/api/analyze":
            return self._send(404, b"not found", "text/plain")
        try:
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            self._json(200, run_analysis(req))
        except (ValueError, LookupError) as e:
            self._json(400, {"error": str(e)})
        except Exception as e:  # surface network/SEC errors to the page instead of a blank failure
            traceback.print_exc()
            self._json(502, {"error": f"{type(e).__name__}: {e}. If this is a network error, check your "
                                      "connection and SEC_USER_AGENT, or try Offline demo."})

    def log_message(self, fmt, *args):
        sys.stderr.write("[ui] " + fmt % args + "\n")


def main():
    port = int(os.getenv("PORT", os.getenv("PORT", os.getenv("EARNINGSIQ_UI_PORT", "8080"))))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"EarningsIQ UI running at {url}  (Ctrl-C to stop)")
    if os.getenv("EARNINGSIQ_NO_BROWSER") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
