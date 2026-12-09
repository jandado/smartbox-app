"""The local server: static UI, a JSON API and one live message socket.

The app is live-only. There is no trace upload, source switching, replay speed
or state timeline; the browser reads the live message log and asks the live
session for current state.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aiohttp import web
from smartbox.protocol import AvailableResellers, parse_path

from . import __version__
from .live import Credentials, LiveSource, LoginError, WriteError
from .messages import Frame, is_write_action

_LOGGER = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"

#: Hostnames the server accepts in the Host header. A browser can be pointed at
#: a name that resolves to loopback (DNS rebinding), so the header must name a
#: host this process was started for.
DEFAULT_ALLOWED_HOSTS = ("127.0.0.1", "::1", "localhost")

_MISSING_UI = """\
The frontend has not been built yet.

    cd frontend && npm install && npm run build

or run `npm run dev` and open http://localhost:5173 (it proxies to this server).
"""

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]

#: Methods that change state and therefore need a same-origin request.
_MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _event_record(event: Frame) -> dict[str, Any]:
    """One served frame, annotated with the device/path locator."""
    record = event.to_record()
    record["write"] = is_write_action(record.get("action"))
    parsed = parse_path(record.get("path"))
    record["origin"] = {
        "dev_id": parsed.dev_id or record.get("dev_id"),
        "node_type": parsed.node_type,
        "addr": parsed.addr,
        "slot": parsed.slot,
        "managed": parsed.managed,
    }
    return record


NO_AUTH: web.AppKey[bool] = web.AppKey("no_auth", bool)
TOKEN: web.AppKey[str] = web.AppKey("token", str)
BOOTSTRAP: web.AppKey[str] = web.AppKey("bootstrap", str)
BOOTSTRAP_USED: web.AppKey[list[bool]] = web.AppKey("bootstrap_used", list)
ALLOWED_HOSTS: web.AppKey[frozenset[str]] = web.AppKey("allowed_hosts", frozenset)
SOURCE: web.AppKey[LiveSource] = web.AppKey("source", LiveSource)


def _host_name(host_header: str) -> str:
    """The hostname from a Host header, without the port or IPv6 brackets."""
    host = host_header.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[1:end] if end > 0 else host
    if host.count(":") == 1:
        return host.rsplit(":", 1)[0]
    return host


@web.middleware
async def token_guard(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Require the per-launch token and a same-origin write.

    The query token is accepted once, on the bootstrap page, and exchanged for
    an HttpOnly cookie. Later requests, including every write, must present
    that cookie, so a copied URL cannot drive the running session.
    """
    app = request.app
    host = _host_name(request.host)
    if host not in app[ALLOWED_HOSTS]:
        _LOGGER.warning(
            "refused Host %r for %s %s", request.host, request.method, request.path
        )
        raise web.HTTPForbidden(text="unexpected Host header\n")
    if request.method in _MUTATING and not _same_origin(request):
        _LOGGER.warning("refused cross-origin %s %s", request.method, request.path)
        raise web.HTTPForbidden(text="cross-origin request\n")
    if app[NO_AUTH]:
        return await handler(request)

    token: str = app[TOKEN]
    cookie_ok = _matches(request.cookies.get("sbx"), token)

    used = app[BOOTSTRAP_USED]
    if (
        request.method == "GET"
        and request.path == "/"
        and not used[0]
        and _matches(request.query.get("t"), app[BOOTSTRAP])
    ):
        used[0] = True
        response = web.HTTPFound("/")
        # A browser-session cookie would strand the user after closing the
        # browser: the bootstrap URL is single-use, so only a restart could
        # mint a new one. Keep the cookie for the life of the process token.
        response.set_cookie(
            "sbx",
            token,
            httponly=True,
            samesite="Strict",
            path="/",
            max_age=7 * 24 * 3600,
        )
        raise response

    if request.method in _MUTATING:
        if cookie_ok:
            return await handler(request)
        _LOGGER.warning("refused unauthenticated %s %s", request.method, request.path)
        raise web.HTTPUnauthorized(text="missing or invalid session token\n")

    if cookie_ok:
        return await handler(request)
    if request.path.startswith("/api/"):
        _LOGGER.warning("refused unauthenticated %s %s", request.method, request.path)
        raise web.HTTPUnauthorized(text="missing or invalid session token\n")
    raise web.HTTPForbidden(text="Open the URL printed by smartbox-app.\n")


def _matches(value: object, token: str) -> bool:
    """Constant-time token comparison; non-ASCII values never match."""
    return (
        isinstance(value, str)
        and value.isascii()
        and secrets.compare_digest(value, token)
    )


def _same_origin(request: web.Request) -> bool:
    """Whether a browser request comes from this exact origin.

    ``Sec-Fetch-Site`` is checked first; ``Origin`` is authoritative when
    present, and ``Referer`` covers clients that send only that header.
    Requests with none of them are non-browser clients (CLI/curl).
    """
    site = request.headers.get("Sec-Fetch-Site")
    if site is not None and site not in {"same-origin", "none"}:
        return False
    origin = request.headers.get("Origin") or request.headers.get("Referer")
    if not origin:
        return True
    parsed = urlsplit(origin)
    return parsed.scheme == request.scheme and parsed.netloc == request.host


async def close_source(app: web.Application) -> None:
    """Release the live session on shutdown."""
    await app[SOURCE].close()


def create_app(
    *,
    source: LiveSource,
    token: str = "",
    no_auth: bool = False,
    bootstrap: str | None = None,
    static_dir: Path = STATIC_DIR,
    allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS,
) -> web.Application:
    if not no_auth and not token:
        raise ValueError("a non-empty token is required unless no_auth is set")
    app = web.Application(middlewares=[token_guard])
    app[NO_AUTH] = no_auth
    app[TOKEN] = token
    app[BOOTSTRAP] = bootstrap or token
    app[BOOTSTRAP_USED] = [False]
    app[ALLOWED_HOSTS] = frozenset(name.lower() for name in allowed_hosts)
    app[SOURCE] = source
    app.on_cleanup.append(close_source)

    def current() -> LiveSource:
        return app[SOURCE]

    def session_record() -> dict[str, Any]:
        active = current()
        payload: dict[str, Any] = {
            "type": "session",
            "mode": "live",
            "live_capable": True,
        }
        if active.info is not None:
            payload.update(active.info.to_record())
        payload["authenticated"] = active.authenticated
        payload["writes_enabled"] = active.writes_enabled
        if active.frames:
            payload["summary"] = active.summary.to_dict()
        return payload

    async def health(request: web.Request) -> web.Response:
        active = current()
        payload = active.state_record().get("payload")
        transport = payload.get("transport") if isinstance(payload, dict) else None
        feed = payload.get("feed") if isinstance(payload, dict) else None
        return web.json_response(
            {
                "ok": True,
                "app": __version__,
                "mode": "live",
                "authenticated": active.authenticated,
                "writes_enabled": active.writes_enabled,
                "live_capable": True,
                "frames": len(active.frames),
                "transport_running": (
                    transport.get("running") if isinstance(transport, dict) else None
                ),
                "feed_available": (
                    feed.get("available") if isinstance(feed, dict) else None
                ),
            }
        )

    async def session_info(request: web.Request) -> web.Response:
        return web.json_response(session_record())

    async def account(request: web.Request) -> web.Response:
        """The login form's prefill, deliberately outside the record/export."""
        return web.json_response({"last_account": current().last_account})

    async def resellers(request: web.Request) -> web.Response:
        rows = [
            {"key": key, "name": reseller.name, "url": reseller.web_url}
            for key, reseller in AvailableResellers.resellers.items()
        ]
        return web.json_response(rows)

    async def login(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="expected a JSON object\n") from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected a JSON object\n")
        credentials = Credentials(
            api_name=str(body.get("api_name", "")),
            username=str(body.get("username", "")),
            password=str(body.get("password", "")),
        )
        try:
            await current().login(credentials)
        except LoginError as err:
            return web.json_response({"error": str(err)}, status=err.status)
        return web.json_response(session_record(), status=200)

    async def logout(request: web.Request) -> web.Response:
        await current().logout()
        return web.json_response({"authenticated": False})

    async def arm(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="expected a JSON object\n") from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected a JSON object\n")
        enabled = body.get("enabled", False)
        if not isinstance(enabled, bool):
            raise web.HTTPBadRequest(text="enabled must be a boolean\n")
        try:
            enabled = await current().arm(enabled)
        except WriteError as err:
            return web.json_response({"error": str(err)}, status=err.status)
        return web.json_response({"writes_enabled": enabled})

    async def write(request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="expected a JSON object\n") from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected a JSON object\n")
        try:
            await current().write(
                dev_id=str(body.get("dev_id", "")),
                key=str(body.get("key", "")),
                action=str(body.get("action", "")),
                value=body.get("value"),
            )
        except WriteError as err:
            return web.json_response({"error": str(err)}, status=err.status)
        return web.json_response({"ok": True})

    async def export(request: web.Request) -> web.StreamResponse:
        active = current()
        records = [session_record(), *(_event_record(frame) for frame in active.frames)]
        text = "\n".join(json.dumps(record, default=str) for record in records) + "\n"
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        return web.Response(
            text=text,
            content_type="application/x-ndjson",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="smartbox-{stamp}.jsonl"'
                ),
                "Cache-Control": "no-store",
            },
        )

    async def state(request: web.Request) -> web.Response:
        return web.json_response(current().state_record())

    async def ws_handler(request: web.Request) -> web.WebSocketResponse:
        if not _same_origin(request):
            raise web.HTTPForbidden(text="cross-origin socket\n")
        active = current()
        if not active.authenticated:
            raise web.HTTPConflict(text="not authenticated\n")

        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        await ws.send_json(session_record())

        async def watch_close() -> None:
            async for message in ws:
                if message.type in {
                    web.WSMsgType.CLOSE,
                    web.WSMsgType.CLOSING,
                    web.WSMsgType.ERROR,
                }:
                    break
            await ws.close()

        watcher = asyncio.create_task(watch_close())
        try:
            since = request.query.get("since", "0")
            try:
                after = int(since)
            except ValueError:
                after = 0
            backlog = active.backlog(after)
            if backlog:
                try:
                    await ws.send_json(
                        {
                            "type": "backlog",
                            "frames": [_event_record(event) for event in backlog],
                        }
                    )
                except ConnectionResetError, RuntimeError:
                    return ws
                after = backlog[-1].seq
            async for event in active.subscribe(after):
                if ws.closed:
                    break
                try:
                    await ws.send_json(_event_record(event))
                except ConnectionResetError, RuntimeError:
                    break
        except ConnectionResetError, RuntimeError:
            pass
        finally:
            watcher.cancel()
            await ws.close()
        return ws

    async def index(request: web.Request) -> web.StreamResponse:
        page = static_dir / "index.html"
        if not page.exists():
            raise web.HTTPServiceUnavailable(text=_MISSING_UI)
        return web.FileResponse(page)

    app.router.add_get("/api/health", health)
    app.router.add_get("/api/account", account)
    app.router.add_get("/api/session", session_info)
    app.router.add_get("/api/resellers", resellers)
    app.router.add_post("/api/login", login)
    app.router.add_post("/api/logout", logout)
    app.router.add_post("/api/arm", arm)
    app.router.add_post("/api/write", write)
    app.router.add_get("/api/state", state)
    app.router.add_get("/api/export", export)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/", index)

    assets = static_dir / "assets"
    if assets.is_dir():
        app.router.add_static("/assets", assets, show_index=False)

    return app
