"""Same-origin integration routes for the public AgentIQ dashboard."""

from __future__ import annotations

import os
import re
import sys
import time
from collections import deque
from pathlib import Path

import httpx
from aiohttp import web
from uagents.communication import send_sync_message
from uagents.resolver import RulesBasedResolver
from uagents_core.contrib.protocols.chat import (
    ChatMessage,
    EndSessionContent,
    TextContent,
)
from uagents_core.identity import Identity

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from integrations.patchbay_policy import map_required

JUDGEIQ_ROOT = REPO_ROOT / "JudgeIQ"
DASHBOARD = REPO_ROOT / "agentiq" / "dashboard.html"
EARNINGS_ADDRESS = "agent1qd0uv6hhfjalsulxeygpkck8sff5c5krgcqk30ytku0g6mfw77ahu7u2j7w"
JUDGE_ADDRESS = "agent1qvayt3kxfewg2dkk8p5e5x4y3jwz4kxdr2edd0cwdf6z8sfc7kjlcj22c62"
PATCH_ADDRESS = "agent1qdrt2knpchq3czpjr3njajzz7p3h0vgpmqfxdg4uwxj8z7uw7hakk0ps7j3"
FACT_ADDRESS = "agent1qv6zcpamkq54hs2cnrfhcf86c63pfjrwknh36ckavuxaf44x85j7ujr3p9c"
PITCH_ADDRESS = "agent1qtukyl3007hxz9qa90hudd5956x9ryc2ds3fz07whce8a800xcjv7yz8hu6"
OWNER = re.compile(r"[A-Za-z0-9:_-]{8,160}")
MARKETPLACE = {
    "EarningsIQ": EARNINGS_ADDRESS,
    "JudgeIQ": JUDGE_ADDRESS,
    "patchbay": PATCH_ADDRESS,
    "Fact Checker": FACT_ADDRESS,
    "Investor Pitch Writer": PITCH_ADDRESS,
}
MARKETPLACE_SEARCHES = {
    "Cocoa Critic": "https://agentverse.ai/?search=Cocoa%20Critic",
    "Verifier": "https://agentverse.ai/?search=Verifier",
}
ACTIVITY = web.AppKey("agentiq_activity", deque)


def record(app, source, message, status="ok"):
    app[ACTIVITY].appendleft(
        {
            "at": int(time.time()),
            "source": source,
            "message": message,
            "status": status,
        }
    )


async def invoke_agent(address, command):
    seed = os.getenv("AGENTIQ_CLIENT_SEED", "")
    if not seed:
        raise web.HTTPServiceUnavailable(
            reason="AgentIQ client seed is not configured."
        )
    sender = Identity.from_seed(seed, 0)
    resolver = RulesBasedResolver(
        {address: "https://agentverse.ai/v1/hosting/submit"}
    )
    message = ChatMessage(
        content=[TextContent(text=command), EndSessionContent()]
    )
    reply = await send_sync_message(
        address,
        message,
        response_type=ChatMessage,
        sender=sender,
        resolver=resolver,
        timeout=45,
    )
    text = "\n".join(
        item.text for item in reply.content if isinstance(item, TextContent)
    ).strip()
    if not text:
        raise ValueError("Hosted agent returned no text.")
    return text


def install_unified_routes(app, origin, results, same_origin, practice, health):
    app[ACTIVITY] = deque(maxlen=200)
    record(app, "agentiq", "Unified dashboard ready.", "ok")

    async def dashboard(request):
        return web.FileResponse(DASHBOARD)

    async def judge_redirect(request):
        raise web.HTTPMovedPermanently(location="/judge/")

    async def judge_asset(request):
        path = request.path.removeprefix("/judge")
        if path in ("", "/"):
            file = JUDGEIQ_ROOT / "index.html"
        elif path == "/app.js":
            file = JUDGEIQ_ROOT / "app.js"
        elif path == "/caption-worklet.js":
            file = JUDGEIQ_ROOT / "caption-worklet.js"
        else:
            raise web.HTTPNotFound()
        return web.FileResponse(file)

    async def earnings_redirect(request):
        raise web.HTTPMovedPermanently(location="/earnings/")

    async def earnings_proxy(request):
        upstream = os.getenv(
            "EARNINGSIQ_UPSTREAM", "http://127.0.0.1:8080"
        ).rstrip("/")
        tail = request.path.removeprefix("/earnings") or "/"
        target = upstream + tail
        if request.query_string:
            target += "?" + request.query_string
        headers = {
            key: value
            for key, value in request.headers.items()
            if key.lower()
            not in ("host", "content-length", "connection", "accept-encoding")
        }
        try:
            async with httpx.AsyncClient(
                timeout=30, trust_env=False, follow_redirects=False
            ) as client:
                response = await client.request(
                    request.method,
                    target,
                    headers=headers,
                    content=await request.read(),
                )
        except (httpx.HTTPError, OSError, TimeoutError) as exc:
            record(request.app, "earningsiq", f"Proxy failed: {exc}", "error")
            raise web.HTTPBadGateway(reason="EarningsIQ is unavailable.") from exc
        response_headers = {
            key: value
            for key, value in response.headers.items()
            if key.lower() in ("content-type", "cache-control", "location")
        }
        body = response.content
        if (
            response.status_code == 200
            and response_headers.get("content-type", "").startswith("text/html")
        ):
            body = body.replace(
                b"<head>",
                b"<head><script>window.EARNINGSIQ_BASE='/earnings';</script>",
                1,
            )
        status = "ok" if response.status_code < 400 else "error"
        record(
            request.app,
            "earningsiq",
            f"{request.method} {tail} -> {response.status_code}",
            status,
        )
        return web.Response(
            status=response.status_code, body=body, headers=response_headers
        )

    async def activity(request):
        return web.json_response({"events": list(request.app[ACTIVITY])})

    async def patchbay(request):
        same_origin(request)
        body = await request.json()
        source = body.get("source")
        required = body.get("required", body.get("target_schema"))
        if not isinstance(source, dict) or not isinstance(required, (dict, list)):
            raise web.HTTPBadRequest(reason="source and required are required.")
        result = map_required(
            source,
            required,
            aliases=body.get("aliases") or {},
            explicit=body.get("explicit") or {},
        )
        status = "ok" if result["valid"] else "error"
        record(
            request.app,
            "patchbay",
            "Required-field validation "
            + ("passed." if result["valid"] else "rejected."),
            status,
        )
        return web.json_response(result)

    async def marketplace_status(request):
        rows = []
        async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
            for name, address in MARKETPLACE.items():
                try:
                    response = await client.get(
                        f"https://agentverse.ai/v1/almanac/agents/{address}"
                    )
                    response.raise_for_status()
                    data = response.json()
                    item = {
                        "name": name,
                        "address": address,
                        "status": data.get("status", "unknown"),
                        "type": data.get("type", "unknown"),
                        "protocols": data.get("protocols", []),
                    }
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    item = {
                        "name": name,
                        "address": address,
                        "status": "unavailable",
                        "error": str(exc),
                    }
                rows.append(item)
                record(
                    request.app,
                    "marketplace",
                    f"{name}: {item['status']}",
                    "ok" if item["status"] == "active" else "error",
                )
        for name, url in MARKETPLACE_SEARCHES.items():
            rows.append(
                {
                    "name": name,
                    "address": None,
                    "status": "marketplace-search",
                    "search_url": url,
                }
            )
        return web.json_response({"agents": rows})

    async def workflow_status(request):
        same_origin(request)
        body = await request.json()
        command = body.get("command", "Presentation status")
        if not isinstance(command, str) or not command.strip():
            raise web.HTTPBadRequest(reason="command is required.")
        try:
            reply = await invoke_agent(EARNINGS_ADDRESS, command)
        except (OSError, TimeoutError, ValueError, TypeError) as exc:
            record(request.app, "earningsiq", f"Workflow status failed: {exc}", "error")
            raise web.HTTPBadGateway(reason=str(exc)) from exc
        record(request.app, "earningsiq", "Presentation status received.", "ok")
        return web.json_response({"reply": reply})

    async def workflow_start(request):
        same_origin(request)
        body = await request.json()
        owner = body.get("owner", "agentiq-dashboard")
        if not isinstance(owner, str) or not OWNER.fullmatch(owner):
            raise web.HTTPBadRequest(reason="Invalid owner.")
        link, _ = results.create(owner)
        try:
            linked = await invoke_agent(
                EARNINGS_ADDRESS, f"Link JudgeIQ {link}"
            )
            started = await invoke_agent(
                EARNINGS_ADDRESS,
                "Prepare me for an NVIDIA investment presentation and keep me updated",
            )
        except (OSError, TimeoutError, ValueError, TypeError) as exc:
            record(request.app, "earningsiq", f"Workflow start failed: {exc}", "error")
            raise web.HTTPBadGateway(reason=str(exc)) from exc
        record(
            request.app,
            "earningsiq",
            "NVIDIA presentation workflow started.",
            "ok",
        )
        return web.json_response(
            {
                "practice_url": f"{origin}/#practice={link}",
                "linked_reply": linked,
                "workflow_reply": started,
            }
        )

    async def marketplace_invoke(request):
        same_origin(request)
        body = await request.json()
        address = body.get("address")
        command = body.get("command")
        if address not in MARKETPLACE.values():
            raise web.HTTPBadRequest(reason="Address is not in the marketplace allowlist.")
        if not isinstance(command, str) or not command.strip():
            raise web.HTTPBadRequest(reason="command is required.")
        try:
            reply = await invoke_agent(address, command)
        except (OSError, TimeoutError, ValueError, TypeError) as exc:
            record(request.app, "marketplace", f"Invocation failed: {exc}", "error")
            raise web.HTTPBadGateway(reason=str(exc)) from exc
        record(request.app, "marketplace", "Hosted agent invocation completed.", "ok")
        return web.json_response({"reply": reply})

    app.router.add_get("/", dashboard)
    app.router.add_get("/judge", judge_redirect)
    app.router.add_get("/judge/", judge_asset)
    app.router.add_get("/judge/app.js", judge_asset)
    app.router.add_get("/judge/caption-worklet.js", judge_asset)
    app.router.add_get("/judge/health", health)
    app.router.add_post("/judge/caption", practice)
    app.router.add_post("/judge/evaluate", practice)
    app.router.add_post("/judge/example-audio", practice)
    app.router.add_post("/judge/history", practice)
    app.router.add_post("/judge/delete", practice)
    app.router.add_post("/judge/coach", practice)
    app.router.add_get("/earnings", earnings_redirect)
    app.router.add_get("/earnings/{tail:.*}", earnings_proxy)
    app.router.add_post("/earnings/{tail:.*}", earnings_proxy)
    app.router.add_get("/api/activity", activity)
    app.router.add_get("/api/marketplace/status", marketplace_status)
    app.router.add_post("/api/patchbay", patchbay)
    app.router.add_post("/api/workflow/status", workflow_status)
    app.router.add_post("/api/workflow/start", workflow_start)
    app.router.add_post("/api/marketplace/invoke", marketplace_invoke)
