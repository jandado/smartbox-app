"""CLI URL rendering and argument helpers."""

from __future__ import annotations

from smartbox_app import cli
from smartbox_app.cli import _allowed_hosts, _display_base


def test_display_base_keeps_the_bound_address_by_default() -> None:
    assert _display_base("127.0.0.1", 8765, None, None) == "http://127.0.0.1:8765/"


def test_display_base_uses_the_container_url_host_and_port() -> None:
    assert _display_base("0.0.0.0", 8765, "localhost", None) == (
        "http://localhost:8765/"
    )
    assert _display_base("0.0.0.0", 8765, "localhost", 18765) == (
        "http://localhost:18765/"
    )


def test_display_base_brackets_ipv6_hosts() -> None:
    assert _display_base("::1", 8765, None, None) == "http://[::1]:8765/"


def test_allowed_hosts_cover_loopback_and_the_display_host() -> None:
    assert _allowed_hosts("0.0.0.0", "localhost") == (
        "127.0.0.1",
        "::1",
        "localhost",
    )
    assert "heater.local" in _allowed_hosts("heater.local", None)


def test_flags_without_the_serve_command_are_still_parsed(monkeypatch) -> None:
    seen = {}

    async def fake_serve(args):
        seen["args"] = args

    monkeypatch.setattr(cli, "_serve", fake_serve)
    assert cli.main(["--port", "0", "--no-browser"]) == 0
    assert seen["args"].port == 0
    assert seen["args"].no_browser is True
