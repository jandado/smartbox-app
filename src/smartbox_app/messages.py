"""Live protocol messages and the raw-first display model.

One record per WebSocket frame or REST exchange. The raw text is the source of
truth; parsed fields exist only so the UI can group and filter by device.
There is no replay, state timeline or request/reply correlation.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Mapping
from dataclasses import asdict, dataclass, is_dataclass
from datetime import UTC, datetime
from typing import Any

REDACTED = "**redacted**"

SECRET_KEYS = frozenset(
    {
        "access_token",
        "authorization",
        "code",
        "cookie",
        "id_token",
        "password",
        "passwd",
        "refresh_token",
        "secret",
        "session",
        "sid",
        "token",
        "x-referer",
    }
)

IDENTITY_KEYS = frozenset(
    {
        "account",
        "email",
        "serial_id",
        "uid",
        "user_id",
        "userid",
        "username",
        "x-serialid",
    }
)

#: Device and tenant ids with a small value space. Hashing a short value such
#: as ``17`` hides nothing, and the box page shows the same value, so it stays
#: readable; a longer serial keeps the hash.
SHORT_IDENTITY_KEYS = frozenset({"serial_id", "x-serialid"})
IDENTIFIER_MIN_LENGTH = 8

_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_TOKEN_IN_URL = re.compile(r"(?i)([?&](?:token|access_token|id_token)=)[^&\"'\s]+")
_JSON_VALUE = r'("(?:[^"\\]|\\.)*"|null|true|false|-?\d+(?:\.\d+)?)'
_SECRET_JSON = re.compile(
    r'("(?:' + "|".join(sorted(SECRET_KEYS)) + r')"\s*:\s*)' + _JSON_VALUE,
    re.IGNORECASE,
)
_IDENTITY_JSON = re.compile(
    r'("(?:' + "|".join(sorted(IDENTITY_KEYS)) + r')"\s*:\s*)' + _JSON_VALUE,
    re.IGNORECASE,
)


_IDENTITY_KEY = secrets.token_bytes(32)


def identity_digest(value: object) -> str:
    """A keyed, non-reversible pseudonym for one identity value.

    The key lives only in this process, so a shared export cannot be matched
    against a candidate list of emails or device ids.
    """
    text = str(value).encode()
    digest = hmac.new(_IDENTITY_KEY, text, hashlib.sha256).hexdigest()[:32]
    return "hmac-sha256:" + digest


def _should_hash_identity(key: str, value: object) -> bool:
    """Whether this identity value is long enough to need a hash."""
    return not (key in SHORT_IDENTITY_KEYS and len(str(value)) < IDENTIFIER_MIN_LENGTH)


def _scrub_identity_json(text: str) -> str:
    """Hash identity values embedded in a JSON text field.

    ``redact`` hashes mapping keys, but a frame's ``raw`` is a JSON string.
    Without this pass the inspector's structured view is redacted while the
    copy/export path still carries the original serial or account value.
    """

    def replace(match: re.Match[str]) -> str:
        prefix, literal = match.groups()
        try:
            value = json.loads(literal)
        except json.JSONDecodeError:
            return match.group(0)
        if value is None or value == "":
            return match.group(0)
        if isinstance(value, str) and value.startswith(("sha256:", "hmac-sha256:")):
            return match.group(0)
        key_match = re.match(r'"([^"]+)"', prefix)
        key = key_match.group(1).lower() if key_match else ""
        if not _should_hash_identity(key, value):
            return match.group(0)
        return prefix + json.dumps(identity_digest(value))

    return _IDENTITY_JSON.sub(replace, text)


def _scrub_secret_json(text: str) -> str:
    """Mask secret values embedded in a JSON text field."""

    def replace(match: re.Match[str]) -> str:
        prefix = match.group(1)
        try:
            json.loads(match.group(2))
        except json.JSONDecodeError:
            return match.group(0)
        return prefix + json.dumps(REDACTED)

    return _SECRET_JSON.sub(replace, text)


def _scrub_text(text: str) -> str:
    text = _BEARER.sub("Bearer " + REDACTED, text)
    text = _TOKEN_IN_URL.sub(r"\1" + REDACTED, text)
    text = _scrub_secret_json(text)
    return _scrub_identity_json(text)


def redact(value: Any) -> Any:
    """Return ``value`` with secrets masked and identities hashed."""
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            lowered = key.lower()
            if lowered in SECRET_KEYS:
                out[key] = REDACTED
            elif lowered in IDENTITY_KEYS:
                if item in (None, ""):
                    out[key] = item
                elif isinstance(item, str) and item.startswith(
                    ("sha256:", "hmac-sha256:")
                ):
                    # Capture redacts, then to_record() redacts again. Keep the
                    # existing pseudonym so both passes agree.
                    out[key] = item
                elif _should_hash_identity(lowered, item):
                    out[key] = identity_digest(item)
                else:
                    out[key] = item
            else:
                out[key] = redact(item)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return _scrub_text(value)
    return value


def wire_safe(value: Any) -> Any:
    """Convert values a client call may carry into JSON-safe evidence."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return wire_safe(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): wire_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [wire_safe(item) for item in value]
    return repr(value)


def stamp(moment: datetime) -> str:
    """ISO timestamp with a Z suffix."""
    return (
        moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    )


@dataclass(frozen=True, slots=True)
class SessionInfo:
    """Who, where and with what."""

    app: str
    library: str
    started: str
    reseller: str
    account: str
    host: str
    platform: str = ""
    source: str = "live"
    note: str = ""

    def to_record(self) -> dict[str, Any]:
        return {
            "type": "session",
            "app": self.app,
            "library": self.library,
            "started": self.started,
            "reseller": self.reseller,
            "account": self.account,
            "host": self.host,
            "platform": self.platform,
            "source": self.source,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class Frame:
    """One protocol message. ``raw`` is the literal wire text."""

    seq: int
    ts: datetime
    direction: str
    kind: str
    channel: str = "ws"
    dev_id: str | None = None
    path: str | None = None
    body: Any = None
    raw: str | None = None
    action: str | None = None

    def to_record(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "type": "frame",
            "seq": self.seq,
            "ts": stamp(self.ts),
            "dir": self.direction,
            "kind": self.kind,
            "channel": self.channel,
        }
        for key, value in (
            ("dev_id", self.dev_id),
            ("path", self.path),
            ("body", self.body),
            ("raw", self.raw),
            ("action", self.action),
        ):
            if value is not None:
                record[key] = redact(wire_safe(value))
        return record


@dataclass(frozen=True, slots=True)
class SessionSummary:
    """Counts for the header/footer."""

    frames: int
    writes: int
    inbound: int
    outbound: int
    started: str
    ended: str
    duration_s: float

    def to_dict(self) -> dict[str, object]:
        return {
            "frames": self.frames,
            "writes": self.writes,
            "inbound": self.inbound,
            "outbound": self.outbound,
            "started": self.started,
            "ended": self.ended,
            "duration_s": self.duration_s,
        }


def is_write_action(action: object) -> bool:
    """Whether a recorded client method changes state.

    The exchange observer reports the client method name (``set_power_limit``,
    ``post``), never the HTTP verb, so the prefix is the discriminator.
    """
    return isinstance(action, str) and (action.startswith("set_") or action == "post")


def summarize(frames: list[Frame]) -> SessionSummary:
    """Summarize the live message log."""
    if not frames:
        return SessionSummary(0, 0, 0, 0, "", "", 0.0)
    inbound = sum(1 for frame in frames if frame.direction == "in")
    outbound = sum(1 for frame in frames if frame.direction == "out")
    writes = sum(
        1
        for frame in frames
        if frame.direction == "out" and is_write_action(frame.action)
    )
    return SessionSummary(
        frames=len(frames),
        writes=writes,
        inbound=inbound,
        outbound=outbound,
        started=frames[0].ts.isoformat(timespec="milliseconds"),
        ended=frames[-1].ts.isoformat(timespec="milliseconds"),
        duration_s=round((frames[-1].ts - frames[0].ts).total_seconds(), 3),
    )
