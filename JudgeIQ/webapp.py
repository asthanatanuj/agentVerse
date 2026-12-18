import asyncio
import os
from pathlib import Path
from uuid import UUID

from aiohttp import web
from dotenv import load_dotenv

import judge
from ledger import Blocked, mode
from scoring import DEFAULT

ROOT = Path(__file__).resolve().parent


@web.middleware
async def local(request, handler):
    if request.host != f"127.0.0.1:{request.transport.get_extra_info('sockname')[1]}":
        raise web.HTTPForbidden()
    try:
        response = await handler(request)
    except Blocked as exc:
        response = web.json_response({"error": str(exc)}, status=400)
    except (ValueError, TypeError, KeyError):
        response = web.json_response(
            {"error": "Invalid request. Check session and input."}, status=400
        )
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; media-src data: blob:; frame-ancestors 'none'",
        }
    )
    return response


async def assets(request):
    return web.FileResponse(ROOT / ("index.html" if request.path == "/" else "app.js"))


async def health(request):
    return web.json_response(
        {"mode": mode(), "criteria": DEFAULT, "limit": judge.limit()}
    )


async def api(request):
    # Random browser capability never goes into URLs, logs or shared agent metadata.
    sid = str(UUID(request.headers["X-JudgeIQ"]))
    if UUID(sid).version != 4 or request.content_type != "application/json":
        raise web.HTTPForbidden()
    body = await request.json()
    body["session_id"] = sid
    if request.path == "/evaluate":
        return web.json_response(
            (await judge.evaluate(judge.Pitch(**body), "browser")).model_dump()
        )
    if request.path == "/example-audio":
        return web.json_response(
            (
                await judge.generate(judge.GenerateExampleRequest(**body), "browser")
            ).model_dump()
        )
    if request.path == "/delete":
        judge.delete("browser", sid)
        return web.json_response({})
    judge.purge()
    session = judge.sessions.get(("browser", sid))
    return web.json_response(
        {"attempts": list(session.attempts.values()) if session else []}
    )


async def cleanup(app):
    async def sweep():
        while True:
            await asyncio.sleep(60)
            judge.purge()

    task = asyncio.create_task(sweep())
    yield
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def create_app():
    app = web.Application(middlewares=[local], client_max_size=14_000_000)
    app.cleanup_ctx.append(cleanup)
    for path in ("/", "/app.js"):
        app.router.add_get(path, assets)
    app.router.add_get("/health", health)
    for path in ("/evaluate", "/example-audio", "/history", "/delete"):
        app.router.add_post(path, api)
    return app


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    web.run_app(
        create_app(),
        host="127.0.0.1",
        port=int(os.getenv("JUDGEIQ_WEB_PORT", "8018")),
        access_log=None,
    )
