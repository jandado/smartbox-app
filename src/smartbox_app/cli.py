"""Command line entry point."""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import logging
import secrets
import signal
import sys
import webbrowser

from aiohttp import web

from . import __version__
from .live import LiveSource
from .server import close_source, create_app


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="smartbox-app",
        description="A local window on the smartbox wire.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="open the UI (default)")
    serve.add_argument("--port", type=int, default=8765, help="0 picks a free port")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument(
        "--url-host",
        help="host printed in the bootstrap URL (container default: localhost)",
    )
    serve.add_argument(
        "--url-port",
        type=int,
        help="port printed in the bootstrap URL (default: the bound port)",
    )
    serve.add_argument("--no-browser", action="store_true")
    serve.add_argument(
        "--no-auth",
        action="store_true",
        help="skip the per-launch token (loopback unless the override below)",
    )
    serve.add_argument(
        "--allow-non-loopback-no-auth",
        action="store_true",
        help="allow --no-auth on a non-loopback bind (container entrypoint)",
    )
    serve.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="WARNING",
        help="stderr log level (default: WARNING)",
    )
    return parser


def _allowed_hosts(host: str, url_host: str | None) -> tuple[str, ...]:
    """Hostnames accepted in the Host header for this bind and display host."""
    names = {"127.0.0.1", "::1", "localhost"}
    if host and host not in {"0.0.0.0", "::"}:
        names.add(host.lower())
    if url_host:
        names.add(url_host.lower())
    return tuple(sorted(names))


def _is_loopback(host: str) -> bool:
    """Whether a bind address stays on this machine."""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() == "localhost"


def _display_base(
    host: str | None, port: int, url_host: str | None, url_port: int | None
) -> str:
    """Build the bootstrap URL base, keeping the bind address out of it."""
    display_host = url_host or host or "127.0.0.1"
    display_host = f"[{display_host}]" if ":" in display_host else display_host
    display_port = url_port or port
    return f"http://{display_host}:{display_port}/"


async def _serve(args: argparse.Namespace) -> None:
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if args.allow_non_loopback_no_auth and not args.no_auth:
        raise SystemExit("--allow-non-loopback-no-auth requires --no-auth")
    if args.no_auth and not _is_loopback(args.host):
        if not args.allow_non_loopback_no_auth:
            raise SystemExit("--no-auth is only allowed on a loopback host")
        print(
            "warning: token auth is disabled on a non-loopback bind; keep the "
            "published port on the host loopback (container). Anything that "
            "can reach the port has full account access.",
            file=sys.stderr,
            flush=True,
        )
    elif not _is_loopback(args.host):
        print(
            "warning: binding beyond loopback; keep the published port on the "
            "host loopback (inside a container, --host 0.0.0.0 is required). "
            "Anyone who can reach the port and holds the URL can read and "
            "write the account.",
            file=sys.stderr,
            flush=True,
        )
    source = LiveSource()
    token = "" if args.no_auth else secrets.token_urlsafe(24)
    bootstrap = "" if args.no_auth else secrets.token_urlsafe(24)
    app = create_app(
        source=source,
        token=token,
        no_auth=args.no_auth,
        bootstrap=bootstrap,
        allowed_hosts=_allowed_hosts(args.host, args.url_host),
    )

    # A connected browser's WebSocket must not hold Ctrl+C hostage: cleanup
    # waits for active handlers, so give it a short bound.
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=1.0)
    await runner.setup()
    site = web.TCPSite(runner, args.host, args.port)
    await site.start()
    host, port = runner.addresses[0][:2]
    base = _display_base(host, port, args.url_host, args.url_port)
    # The URL carries a one-use bootstrap token; the cookie it sets is a
    # separate value, so argv capture after startup does not replay the session.
    url = base if args.no_auth else f"{base}?t={bootstrap}"

    # Flush explicitly: stdout is block-buffered when redirected, and the URL
    # is the only thing the reader needs.
    print(f"smartbox-app {__version__}", flush=True)
    print("  live  checking the saved session (writes are armed in the UI)", flush=True)
    print(f"  {url}", flush=True)
    if args.no_browser:
        print("  (opening a browser is disabled)", flush=True)
    else:
        asyncio.get_running_loop().call_later(0.5, webbrowser.open, url)

    # Bind before contacting the vendor so the health endpoint answers while a
    # slow resume is still running. The UI refreshes the session when it lands.
    resume_task = asyncio.create_task(source.resume(), name="resume-session")

    def _resume_done(task: asyncio.Task[bool]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logging.getLogger(__name__).warning(
                "saved session resume failed: %s", error
            )

    resume_task.add_done_callback(_resume_done)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows
            pass
    try:
        await stop.wait()
    finally:
        resume_task.cancel()
        await asyncio.gather(resume_task, return_exceptions=True)
        # Release the active source first: a live transport also ends the UI's
        # socket streams, so the server has no handler left to wait for.
        await close_source(app)
        await runner.cleanup()


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if not raw or raw[0] not in {"serve", "-h", "--help", "--version"}:
        raw = ["serve", *raw]
    args = _parser().parse_args(raw)
    try:
        asyncio.run(_serve(args))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
