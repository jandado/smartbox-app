"""Parser flags for the tokenless container mode."""

from __future__ import annotations

from smartbox_app.cli import _parser


def test_no_auth_override_flag_parses() -> None:
    args = _parser().parse_args(["serve", "--no-auth", "--allow-non-loopback-no-auth"])
    assert args.no_auth is True
    assert args.allow_non_loopback_no_auth is True


def test_no_auth_defaults_to_loopback_only() -> None:
    args = _parser().parse_args(["serve", "--no-auth"])
    assert args.no_auth is True
    assert args.allow_non_loopback_no_auth is False
