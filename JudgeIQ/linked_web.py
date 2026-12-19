"""Public ASI:One bridge for the existing JudgeIQ browser app."""

import asyncio
import json
import os
import re
import sys
from hmac import compare_digest
from pathlib import Path

import judge
import webapp
from aiohttp import web
from billing import Blocked
from linked_sessions import COOKIE, SESSION_TTL, Results

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from agentiq.unified import install_unified_routes, record

TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
CODE = re.compile(r"[A-Za-z0-9_-]{16}")
OWNER = re.compile(r"[A-Za-z0-9:_-]{8,160}")
LINKED_OWNER = "asi-browser"


def create_app(origin, service_secret, db_path):
    host = origin.removeprefix("https://")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]+", host) or len(service_secret) < 40:
        raise ValueError(
            "Configure an HTTPS public hostname and a strong bridge secret."
        )
    results = Results(db_path)
    jobs = asyncio.Semaphore(2)
    locks = [asyncio.Lock() for _ in range(16)]

    @web.middleware
    async def public(request, handler):
        if request.host != host:
            raise web.HTTPForbidden()
        try:
            response = await handler(request)
        except Blocked as exc:
            response = web.json_response({"error": str(exc)}, status=400)
        except web.HTTPException as exc:
            response = web.json_response({"error": exc.reason}, status=exc.status)
        except (KeyError, TypeError, ValueError, RecursionError):
            response = web.json_response({"error": "Invalid request."}, status=400)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "microphone=(self), camera=()",
                "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-src 'self'; media-src data: blob:; frame-ancestors 'none'; base-uri 'none'",
            }
        )
        return response

    def same_origin(request):
        if request.headers.get("Origin") != origin:
            raise web.HTTPForbidden()

    async def health(request):
        response = await webapp.health(request)
        config = json.loads(response.body)
        config.update(
            linked=True, connected=bool(results.browser(request.cookies.get(COOKIE)))
        )
        record(request.app, "judgeiq", "Health check completed.", "ok")
        return web.json_response(config)

    async def small_json(request):
        if not 0 < (request.content_length or 0) <= 1024:
            raise web.HTTPBadRequest()
        return await request.json()

    async def exchange(request):
        same_origin(request)
        token = (await small_json(request)).get("token", "")
        cookie = results.redeem(token) if TOKEN.fullmatch(token) else None
        if not cookie:
            raise Blocked(
                "Practice link expired or already opened. Ask JudgeIQ for a new link."
            )
        response = web.json_response({"connected": True})
        response.set_cookie(
            COOKIE,
            cookie,
            max_age=SESSION_TTL,
            secure=True,
            httponly=True,
            samesite="Strict",
            path="/",
        )
        return response

    async def agent(request):
        if not compare_digest(
            request.headers.get("Authorization", ""), f"Bearer {service_secret}"
        ):
            raise web.HTTPForbidden()
        body = await small_json(request)
        owner = body["owner"]
        if not OWNER.fullmatch(owner):
            raise web.HTTPBadRequest()
        if request.path == "/bridge/create":
            link, code = results.create(owner)
            return web.json_response(
                {"url": f"{origin}/#practice={link}", "code": code}
            )
        code = body.get("code", "")
        data = results.chat(owner, code) if CODE.fullmatch(code) else None
        if data is None:
            raise web.HTTPNotFound(
                reason="Practice results are unavailable for this sender and code."
            )
        return web.json_response(data)

    async def practice(request):
        same_origin(request)
        cookie = request.cookies.get(COOKIE)
        row = results.browser(cookie)
        if row is None:
            raise web.HTTPUnauthorized(
                reason="Open a practice link from JudgeIQ in ASI:One."
            )
        path = request.path.removeprefix("/judge")
        if path == "/caption":
            return await webapp.caption(request)
        sid = row["id"]
        lock = locks[int(sid[:8], 16) % len(locks)]
        async with lock, jobs:
            row = results.browser(cookie)
            if row is None:
                raise web.HTTPUnauthorized()
            if path == "/delete":
                judge.delete(LINKED_OWNER, sid)
                results.delete(sid)
                response = web.json_response({})
                response.set_cookie(
                    COOKIE,
                    "",
                    max_age=0,
                    secure=True,
                    httponly=True,
                    samesite="Strict",
                    path="/",
                )
                return response
            session = judge.find(LINKED_OWNER, sid, create=True)
            session.config = row["config"]
            session.goal = row["goal"]
            session.paused = bool(row["paused"])
            session.attempts = json.loads(row["attempts"])
            session.audio = json.loads(row["narration"])
            if path == "/history":
                return web.json_response(
                    {
                        "attempts": list(session.attempts.values()),
                        "coaching": judge.coaching_view(session),
                    }
                )
            body = await request.json()
            body["session_id"] = sid
            if path == "/coach":
                plan = await judge.update_coaching(LINKED_OWNER, sid, body)
                results.save(sid, session)
                return web.json_response(plan)
            if path == "/evaluate":
                outcome = await judge.evaluate(judge.Pitch(**body), LINKED_OWNER)
            else:
                outcome = await judge.generate(
                    judge.GenerateExampleRequest(**body), LINKED_OWNER
                )
            if not outcome.error:
                results.save(sid, session)
            data = outcome.model_dump()
            if request.path == "/evaluate":
                data["coaching"] = judge.coaching_view(session)
            return web.json_response(data)

    async def cleanup(app):
        async def sweep():
            while True:
                await asyncio.sleep(60)
                results.sweep()
                judge.purge()

        task = asyncio.create_task(sweep())
        yield
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    app = web.Application(middlewares=[public], client_max_size=14_000_000)
    app[webapp.PREVIEW_LOCK] = asyncio.Lock()
    app.cleanup_ctx.append(cleanup)
    for path in ("app.js", "caption-worklet.js"):
        path = "/" + path
        app.router.add_get(path, webapp.assets)
    app.router.add_get("/health", health)
    app.router.add_post("/exchange", exchange)
    for path in ("/bridge/create", "/bridge/results"):
        app.router.add_post(path, agent)
    for path in (
        "/caption",
        "/evaluate",
        "/example-audio",
        "/history",
        "/delete",
        "/coach",
    ):
        app.router.add_post(path, practice)
    install_unified_routes(app, origin, results, same_origin, practice, health)
    return app


if __name__ == "__main__":
    from dotenv import load_dotenv

    root = Path(__file__).resolve().parent
    load_dotenv(root / ".env")
    load_dotenv(root / ".private" / "bridge.env")
    seed_path = root / ".private" / "workflow-client.seed"
    if not os.getenv("AGENTIQ_CLIENT_SEED") and seed_path.exists():
        os.environ["AGENTIQ_CLIENT_SEED"] = seed_path.read_text().strip()
    web.run_app(
        create_app(
            os.environ["JUDGEIQ_PUBLIC_ORIGIN"],
            os.environ["JUDGEIQ_BRIDGE_SECRET"],
            root / ".private" / "results.sqlite",
        ),
        host="127.0.0.1",
        port=8021,
        access_log=None,
    )
