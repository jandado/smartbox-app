"""Ownership guards for the app adapter."""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "smartbox_app"

FORBIDDEN_MODULES = {
    "smartbox.core.engine",
    "smartbox.protocol.client",
    "smartbox.protocol.ws_user",
}
FORBIDDEN_NAMES = {"SmartboxEngine", "SmartboxClient", "WsUserTransport"}
#: A forbidden submodule imported through its package (``from smartbox.core
#: import engine``).
FORBIDDEN_SUBMODULES = {
    "smartbox.core": {"engine"},
    "smartbox.protocol": {"client", "ws_user"},
}


def test_app_does_not_import_the_engine_client_or_transport() -> None:
    """LiveSource consumes the session; the wire stays behind it."""
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module in FORBIDDEN_MODULES:
                    offenders.append(f"{path.name}: from {module}")
                forbidden = FORBIDDEN_SUBMODULES.get(module, set())
                offenders.extend(
                    f"{path.name}: from {module} import {alias.name}"
                    for alias in node.names
                    if alias.name in forbidden
                )
                offenders.extend(
                    f"{path.name}: {module}.{alias.name}"
                    for alias in node.names
                    if alias.name in FORBIDDEN_NAMES
                )
            elif isinstance(node, ast.Import):
                offenders.extend(
                    f"{path.name}: import {alias.name}"
                    for alias in node.names
                    if alias.name in FORBIDDEN_MODULES
                )
    assert not offenders, offenders


def test_app_does_not_construct_node_facts() -> None:
    """Facts come from the session catalog or the node view."""
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"NodeFacts", "facts_for"}
            ):
                offenders.append(f"{path.name}:{node.lineno}")
    assert not offenders, offenders
