"""Live capture: the library driving a real account.

The app hands the session a raw WS frame observer and a REST exchange observer,
so it can show both directions without owning the client or transport:

* ``_on_raw_frame`` keeps the literal WS text and a small locator index.
* ``_on_exchange`` records each REST request/response/error the session makes.
* State is read back from the session's public surface on demand.
* Write validation and action dispatch live in :mod:`smartbox_app.writes`.
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import logging
import os
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from smartbox.core import DeviceState, NodeState
from smartbox.device import (
    Capabilities,
    NodeFacts,
    code_info,
    product_code,
    target_temperature,
)
from smartbox.protocol import (
    AuthConfig,
    AuthError,
    AvailableResellers,
    ResellerNotExistError,
    SmartboxError,
    TransportUnsupportedError,
    api_base_url,
)
from smartbox.session import Exchange, SmartboxSession
from smartbox.token_cache import FileTokenCache, account_stamp, default_cache_path

from . import __version__
from .controls import (
    NodePrefs,
    build_controls,
    build_schedule,
    capabilities_for,
    merged_state,
)
from .limits import POWER_LIMIT_MAX, POWER_LIMIT_MIN
from .messages import (
    Frame,
    SessionInfo,
    SessionSummary,
    identity_digest,
    is_write_action,
    redact,
    wire_safe,
)
from .writes import (
    DEVICE_ACTIONS,
    WRITE_ACTIONS,
    WriteError,
    node_units,
    number_or_none,
    setpoint_bounds,
    write_device,
    write_node,
)

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "BUFFER",
    "DEVICE_ACTIONS",
    "WRITE_ACTIONS",
    "Credentials",
    "LiveSource",
    "LoginError",
    "WriteError",
]

#: Events kept for a reconnecting client and for the report.
BUFFER = 2000


class LoginError(Exception):
    """The account, the brand or the reply was rejected."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


#: ``AuthConfig`` refuses an empty password, and it needs one only for the
#: fallback password grant after a dead refresh token. A resume never intends
#: to use it; if the token turns out to be dead the grant fails once and the UI
#: asks for the password. A library that accepted ``password=None`` would drop
#: that request entirely.
_RESUME_PASSWORD = "resume-from-refresh-token"


@dataclass(frozen=True, slots=True)
class Credentials:
    api_name: str
    username: str
    password: str


def _digest(value: str) -> str:
    return identity_digest(value)


def _library_version() -> str:
    try:
        return importlib.metadata.version("smartbox")
    except importlib.metadata.PackageNotFoundError:  # pragma: no cover - installed
        return "unknown"


def _number(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, dict):
        return _number(value.get("power_limit", 0))
    try:
        return int(str(value))
    except TypeError, ValueError:
        return 0


class LiveSource:
    """One live account: login, capture, and a fan-out for the UI."""

    def __init__(
        self,
        *,
        session_factory: Callable[..., Awaitable[SmartboxSession]] | None = None,
        account_file: Path | None = None,
        token_cache_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.info: SessionInfo | None = None
        self.frames: list[Frame] = []
        self.authenticated = False
        self.writes_enabled = False

        self._session_factory = session_factory
        self._token_cache_factory = token_cache_factory or _default_token_cache
        self._account_file = (
            Path(account_file) if account_file is not None else _default_account_file()
        )
        self._account: dict[str, str] | None = None
        self._session: SmartboxSession | None = None
        self._cache: FileTokenCache | None = None

        self._seq = 0
        self._started_at: datetime | None = None
        self._totals = {"frames": 0, "writes": 0, "inbound": 0, "outbound": 0}
        self._first_ts: datetime | None = None
        self._last_ts: datetime | None = None
        self._homes: list[object] | None = None
        self._subscribers: set[asyncio.Queue[Frame | None]] = set()
        self._dropped = 0
        self._device_names: dict[str, str] = {}
        self._node_names: dict[str, str] = {}
        self._prefs: dict[tuple[str, str], NodePrefs] = {}
        self._lock = asyncio.Lock()

    # --- lifecycle -------------------------------------------------------

    async def login(
        self, credentials: Credentials, *, resume: bool = False
    ) -> SessionInfo:
        """Serialize login attempts so two tabs cannot open two sessions."""
        async with self._lock:
            return await self._login(credentials, resume=resume)

    async def _login(
        self, credentials: Credentials, *, resume: bool = False
    ) -> SessionInfo:
        """Grant, prove the account, then start the socket.

        ``resume`` is the silent path: the brand and email come from the last
        session and the password is absent, so the cached refresh token is the
        only credential. When it is dead the vendor rejects the refresh, the
        cache is cleared, and the UI asks for a password.
        """
        if self.authenticated:
            raise LoginError("this session is already connected", status=409)
        if self._session is not None:
            await self._session.close()
        self._reset()

        api_name = credentials.api_name.strip()
        username = credentials.username.strip()
        if not api_name or not username:
            raise LoginError("brand and email are required")
        password = credentials.password
        if not password:
            if not resume:
                raise LoginError("brand, email and password are required")
            password = _RESUME_PASSWORD

        try:
            reseller = AvailableResellers(api_url=api_name).reseller
        except ResellerNotExistError as err:
            raise LoginError(f"unknown brand {api_name!r}") from err

        config = AuthConfig(
            api_host=api_base_url(reseller),
            basic_auth_creds=reseller.basic_auth,
            serial_id=str(reseller.serial_id),
            username=username,
            password=password,
            referer=reseller.web_url or None,
        )

        cache = self._token_cache_factory(
            api_name, config.serial_id, username, config.api_host
        )
        stored = await cache.async_load()
        self._cache = cache
        if resume and stored is None:
            raise LoginError(
                "the saved session is no longer available — sign in again",
                status=401,
            )

        connect = self._session_factory or SmartboxSession.connect
        try:
            session = await connect(
                config=config,
                reseller=reseller,
                initial_tokens=stored,
                on_grant=cache.async_save,
                on_raw_frame=self._on_raw_frame,
                on_exchange=self._on_exchange,
            )
        except AuthError as err:
            if resume:
                await cache.async_clear()
                raise LoginError(
                    "the saved session expired — sign in again", status=401
                ) from err
            raise LoginError(
                "authentication failed — check the brand, the email and the password",
                status=401,
            ) from err
        except TransportUnsupportedError as err:
            raise LoginError(str(err), status=502) from err
        except (SmartboxError, OSError) as err:
            raise LoginError(
                f"the vendor API rejected the request: {err}", status=502
            ) from err

        self._session = session
        session.resume()
        info = SessionInfo(
            app=f"smartbox-app {__version__}",
            library=f"smartbox {_library_version()}",
            started=datetime.now(UTC).isoformat(timespec="milliseconds"),
            reseller=reseller.name,
            account=_digest(username),
            host=urlsplit(config.api_host).hostname or config.api_host,
            platform=sys.platform,
            source="live",
        )
        self.info = info
        self._started_at = datetime.now(UTC)
        self._device_names = {
            device.dev_id: device.name for device in session.catalog.devices
        }
        self.authenticated = True
        self._account = {"api_name": api_name, "username": username}
        self._remember(api_name, username)
        return info

    async def close(self) -> None:
        async with self._lock:
            await self._close()

    async def _close(self) -> None:
        for queue in list(self._subscribers):
            self._offer(queue, None)
        self._subscribers.clear()
        # Close the socket first so a run blocked on it wakes immediately;
        # engine.stop() then cancels the supervisor without waiting out its
        # full timeout.
        if self._session is not None:
            await self._session.close()
        self._reset()

    # --- session persistence ---------------------------------------------

    @property
    def last_account(self) -> dict[str, str] | None:
        """Brand and email of the last session, for the login form."""
        return self._account or self._read_account()

    async def resume(self) -> bool:
        """Try the saved session before showing the form."""
        account = self._read_account()
        if account is None:
            return False
        try:
            await self.login(
                Credentials(account["api_name"], account["username"], ""),
                resume=True,
            )
        except LoginError:
            # ``_account`` still holds the identity, so the card is prefilled.
            self._account = account
            return False
        return True

    async def logout(self) -> None:
        """Forget the session: token cache, account file, captured traffic."""
        async with self._lock:
            cache = self._cache
            await self._close()
            if cache is not None:
                await cache.async_clear()
            self._forget_account()
            self._account = None

    def _read_account(self) -> dict[str, str] | None:
        try:
            data = json.loads(self._account_file.read_text(encoding="utf-8"))
        except OSError, ValueError:
            return None
        if not isinstance(data, dict):
            return None
        api_name = str(data.get("api_name", "")).strip()
        username = str(data.get("username", "")).strip()
        if not api_name or not username:
            return None
        return {"api_name": api_name, "username": username}

    def _remember(self, api_name: str, username: str) -> None:
        """Store the identity (never the password) for the next start."""
        try:
            parent = self._account_file.parent
            parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(parent, 0o700)
            fd, temporary = tempfile.mkstemp(
                prefix=f".{self._account_file.name}.", dir=parent
            )
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(
                        {"api_name": api_name, "username": username},
                        handle,
                    )
                os.replace(temporary, self._account_file)
            except BaseException:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
        except OSError:
            _LOGGER.debug("could not remember the account for the next start")

    def _forget_account(self) -> None:
        try:
            self._account_file.unlink()
        except OSError:
            pass

    def _reset(self) -> None:
        """Drop the session and its traffic so a new login starts clean."""
        for queue in list(self._subscribers):
            self._offer(queue, None)
        self._subscribers.clear()
        self.frames = []
        self._homes = None
        self._dropped = 0
        self._seq = 0
        self._device_names = {}
        self._node_names = {}
        self._prefs = {}
        self._session = None
        self._cache = None
        self.info = None
        self._started_at = None
        self._totals = {"frames": 0, "writes": 0, "inbound": 0, "outbound": 0}
        self._first_ts = None
        self._last_ts = None
        self.authenticated = False
        self.writes_enabled = False

    # --- writes ----------------------------------------------------------

    async def arm(self, enabled: bool) -> bool:
        """Arm or disarm writes for this session (the UI default is off)."""
        if not self.authenticated:
            raise WriteError("no live session", status=403)
        self.writes_enabled = bool(enabled)
        _LOGGER.info("writes %s", "armed" if self.writes_enabled else "disarmed")
        return self.writes_enabled

    async def write(self, dev_id: str, key: str, action: str, value: object) -> None:
        """Run one allow-listed operation through ``session.writes``.

        The session's engine does the POST, the optimistic merge, the
        per-node lock and the confirmation window; this method checks the
        session guard and delegates validation/dispatch to :mod:`writes`.
        """
        session = self._session
        if not self.authenticated or session is None:
            raise WriteError("no live session", status=403)
        if not self.writes_enabled:
            _LOGGER.warning("refused write %s %s/%s: writes off", action, dev_id, key)
            raise WriteError("writes are not armed for this session", status=403)
        if action not in WRITE_ACTIONS:
            _LOGGER.warning("refused write %r: unknown action", action)
            raise WriteError(f"unknown action {action!r}")

        if session.device(dev_id) is None:
            raise WriteError("unknown box", status=404)

        try:
            if action in DEVICE_ACTIONS:
                await write_device(session, dev_id, action, value)
            else:
                await write_node(
                    session,
                    dev_id,
                    key,
                    action,
                    value,
                    facts=self.facts(dev_id, key),
                    prefs=self._node_prefs(dev_id, key),
                )
        except WriteError:
            raise
        except (KeyError, TypeError, ValueError) as err:
            raise WriteError(str(err)) from err
        except SmartboxError as err:
            raise WriteError(
                f"the vendor rejected the write: {err}", status=502
            ) from err

    def _node_prefs(self, dev_id: str, key: str) -> NodePrefs:
        """Return the app-side activation values for one node."""
        return self._prefs.setdefault((dev_id, key), NodePrefs())

    def _prefs_for_read(self, dev_id: str, key: str) -> NodePrefs:
        """Read preferences without creating an entry for an untouched node."""
        return self._prefs.get((dev_id, key), NodePrefs())

    def facts(self, dev_id: str, key: str) -> NodeFacts:
        """Identity facts from the session catalog (or the live node)."""
        session = self._session
        if session is None:
            raise WriteError("no live session", status=403)
        try:
            return session.facts(dev_id, key)
        except KeyError as err:
            raise WriteError("unknown node", status=404) from err

    def _facts_or_none(self, dev_id: str, key: str) -> NodeFacts | None:
        """Facts for a state snapshot; one odd node must not fail the payload."""
        try:
            return self.facts(dev_id, key)
        except WriteError:
            return None

    # --- streaming -------------------------------------------------------

    def backlog(self, since: int = 0) -> list[Frame]:
        """Frames after ``since``, for one bulk replay message."""
        return [frame for frame in self.frames if frame.seq > since]

    async def subscribe(self, since: int = 0) -> AsyncIterator[Frame]:
        """Yield the backlog after ``since``, then live frames.

        The queue is bounded: a browser tab that stops reading loses the
        oldest frames instead of growing the server's memory without limit.
        """
        queue: asyncio.Queue[Frame | None] = asyncio.Queue(maxsize=BUFFER)
        self._subscribers.add(queue)
        try:
            backlog = [frame for frame in self.frames if frame.seq > since]
            last = backlog[-1].seq if backlog else since
            for event in backlog:
                yield event
            while True:
                item = await queue.get()
                if item is None:
                    return
                if item.seq <= last:
                    continue
                last = item.seq
                yield item
        finally:
            self._subscribers.discard(queue)

    @property
    def summary(self) -> SessionSummary:
        """Session totals, independent of the capped frame buffers."""
        if not self._totals["frames"] or self._first_ts is None:
            return SessionSummary(0, 0, 0, 0, "", "", 0.0)
        assert self._last_ts is not None
        return SessionSummary(
            frames=self._totals["frames"],
            writes=self._totals["writes"],
            inbound=self._totals["inbound"],
            outbound=self._totals["outbound"],
            started=self._first_ts.isoformat(timespec="milliseconds"),
            ended=self._last_ts.isoformat(timespec="milliseconds"),
            duration_s=round((self._last_ts - self._first_ts).total_seconds(), 3),
        )

    # --- capture ---------------------------------------------------------

    async def _on_raw_frame(self, text: str) -> None:
        """Record the literal WS text and a disposable locator index."""
        kind = "raw"
        dev_id: str | None = None
        path: str | None = None
        body: object = None
        try:
            frame = json.loads(text)
        except json.JSONDecodeError:
            kind = "malformed"
            body = text
        else:
            if not isinstance(frame, dict):
                kind = "non_object"
                body = frame
            else:
                event = frame.get("event")
                if event == "all_data":
                    kind = "snapshot"
                    body = frame.get("data")
                    if isinstance(body, list):
                        self._homes = body
                    self._learn_names(body)
                elif event == "update":
                    kind = "update"
                    dev_id = frame.get("devid")
                    data = frame.get("data")
                    if isinstance(data, dict):
                        path = data.get("path")
                        body = data.get("body")
                else:
                    kind = str(event or "unknown")
                    body = frame
        self._add_frame(
            direction="in",
            kind=kind,
            dev_id=dev_id,
            path=path,
            body=body,
            raw=text,
        )

    async def _on_exchange(self, exchange: Exchange) -> None:
        """Record one REST request/response as raw JSON evidence."""
        path = exchange.path
        dev_id = None
        if path and path.startswith("devs/"):
            dev_id = path.split("/", 2)[1]
        elif isinstance(exchange.request, (list, tuple)) and exchange.request:
            # get_nodes/get_power_limit carry the box id as the first client
            # argument even when the method has no node-shaped wire path.
            candidate = exchange.request[0]
            if isinstance(candidate, str):
                dev_id = candidate
        payload = {
            "method": exchange.method,
            "path": path,
            "request": exchange.request,
            "response": exchange.response,
            "error": exchange.error,
            "ms": exchange.elapsed_ms,
        }
        if exchange.method == "get_devices" and isinstance(exchange.response, list):
            # Keep the last full device tree so a reload after the frame has
            # left the ring buffer can still populate the rail.
            self._homes = exchange.response
        self._add_frame(
            direction="out",
            kind="exchange",
            channel="rest",
            dev_id=dev_id,
            path=path,
            body=payload,
            raw=json.dumps(payload, default=str),
            action=exchange.method,
        )

    def _learn_names(self, payload: object) -> None:
        if not isinstance(payload, list):
            return
        for home in payload:
            if not isinstance(home, dict):
                continue
            for device in home.get("devs") or []:
                dev_id = str(device.get("dev_id", ""))
                for node in (device.get("devData") or {}).get("nodes") or []:
                    key = f"{node.get('type')}/{node.get('addr')}"
                    name = node.get("name")
                    if dev_id and name:
                        self._node_names[f"{dev_id}|{key}"] = str(name)

    def _add_frame(self, **fields: Any) -> Frame:
        # Redact at capture: the buffers and a future reader never hold raw
        # secrets or account identifiers. to_record() redacts again harmlessly.
        if fields.get("body") is not None:
            fields["body"] = redact(wire_safe(fields["body"]))
        if fields.get("raw") is not None:
            raw = fields["raw"]
            fields["raw"] = (
                redact(raw) if isinstance(raw, str) else redact(wire_safe(raw))
            )
        self._seq += 1
        frame = Frame(seq=self._seq, ts=datetime.now(UTC), **fields)
        self._totals["frames"] += 1
        if frame.direction == "in":
            self._totals["inbound"] += 1
        else:
            self._totals["outbound"] += 1
            if is_write_action(frame.action):
                self._totals["writes"] += 1
        if self._first_ts is None:
            self._first_ts = frame.ts
        self._last_ts = frame.ts
        self._publish(frame)
        self.frames.append(frame)
        if len(self.frames) > BUFFER:
            del self.frames[0]
        return frame

    def _offer(self, queue: asyncio.Queue[Frame | None], item: Frame | None) -> None:
        """Put without blocking; drop the oldest frame when the queue is full."""
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            if item is None:
                return
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            self._dropped += 1
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:
                pass

    def _publish(self, event: Frame) -> None:
        for queue in list(self._subscribers):
            self._offer(queue, event)

    # --- state -----------------------------------------------------------

    def state_record(self) -> dict[str, object]:
        """Current live diagnostics, read on demand (never replayed)."""
        return {"type": "state", "payload": self._payload()}

    def _payload(self) -> dict[str, object]:
        session = self._session
        started = self._started_at
        expiry = session.token_expiry if session is not None else None
        now = datetime.now(UTC)
        pending: dict[tuple[str, str], Any] = {}
        if session is not None:
            for deadline in session.deadlines:
                if deadline.kind == "write":
                    pending[(deadline.dev_id, deadline.node_key)] = deadline
        return {
            "mode": "live",
            "power_limit_min": POWER_LIMIT_MIN,
            "power_limit_max": POWER_LIMIT_MAX,
            "uptime_s": round((now - started).total_seconds(), 1) if started else 0.0,
            "auth": {
                "expires_in_s": (
                    int(expiry.timestamp() - time.time())
                    if expiry is not None
                    else None
                ),
                "origin": (session.token_origin if session is not None else None),
            },
            "transport": session.transport_facts if session is not None else {},
            "feed": dict(session.feed.facts) if session is not None else {},
            "homes": self._homes or [],
            "devices": (
                [
                    self._device_block(dev_id, device, pending)
                    for dev_id, device in session.world.devices.items()
                ]
                if session is not None
                else []
            ),
        }

    def _device_block(
        self,
        dev_id: str,
        device: DeviceState,
        pending: dict[tuple[str, str], Any],
    ) -> dict[str, object]:
        away = device.away or {}
        entry = self._session.catalog.device(dev_id) if self._session else None
        return {
            "dev_id": dev_id,
            "name": self._device_names.get(dev_id, dev_id[:8]),
            "connected": device.connected is True,
            "away": bool(away.get("away")),
            "power_limit": _number(device.power_limit),
            "box_power_limit_available": (
                entry.box_power_limit_available if entry is not None else True
            ),
            "model_id": entry.model_id if entry is not None else None,
            "sw_version": entry.sw_version if entry is not None else None,
            "serial_number": entry.serial_number if entry is not None else None,
            "nodes": [
                self._node_block(dev_id, key, node, pending.get((dev_id, key)))
                for key, node in device.node_states.items()
            ],
        }

    def _node_block(
        self,
        dev_id: str,
        key: str,
        node: NodeState,
        deadline: Any,
    ) -> dict[str, object]:
        kind, _, addr = key.partition("/")
        facts = self._facts_or_none(dev_id, key)
        caps = None
        if facts is not None:
            try:
                caps = capabilities_for(facts)
            except Exception:  # noqa: BLE001 - a snapshot must not fail on one node
                _LOGGER.debug("could not resolve capabilities for %s/%s", dev_id, key)
        merged = merged_state(node, facts) if facts is not None else node
        locked = merged.status.get("locked")
        units = node_units(facts) if facts is not None else "C"
        controls = (
            build_controls(
                facts,
                caps,
                units=units,
                prefs=self._prefs_for_read(dev_id, key),
            )
            if facts is not None and caps is not None
            else []
        )
        schedule = (
            build_schedule(facts, caps, merged)
            if facts is not None and caps is not None
            else {"kind": "none", "editable": False}
        )
        return {
            "key": key,
            "type": kind,
            "addr": addr,
            "name": self._node_names.get(f"{dev_id}|{key}", key),
            "available": node.available is not False,
            "revision": node.revision,
            "status": merged.status,
            "setup": merged.setup,
            "prog": merged.prog,
            "version": merged.version,
            "units": units,
            "target": _target(facts, merged, kind),
            "setpoint_bounds": setpoint_bounds(facts, caps),
            "profile": _profile_payload(caps),
            "boost": {
                "available": caps.boost.available if caps else False,
                "path": caps.boost.path if caps else None,
                "active": merged.status.get("boost") is True,
            },
            "lock": {
                "available": locked is not None,
                "kind": caps.lock.kind if caps else "bool",
                "endpoint": caps.lock.endpoint if caps else "status",
                "on": locked not in (None, False, 0),
            },
            "controls": controls,
            "schedule": schedule,
            "deadline": (
                {
                    "kind": deadline.kind,
                    "slot": deadline.slot,
                    "expires_in": round(deadline.expires_in, 1),
                }
                if deadline is not None
                else None
            ),
        }


def _target(facts: NodeFacts | None, node: NodeState, node_type: str) -> float | None:
    """Return the node's current target in its display unit."""
    if facts is None:
        return number_or_none(node.status.get("stemp"))
    try:
        return target_temperature(
            node_type,
            node.status,
            node.prog,
            product_code(facts.pid),
        )
    except KeyError:
        return number_or_none(node.status.get("stemp"))


def _profile_payload(caps: Capabilities | None) -> dict[str, object] | None:
    """The identity and bounds block the node panel reads."""
    if caps is None:
        return None
    profile = caps.profile
    info = code_info(profile.code) if profile.code else None
    bounds = profile.prog_bounds
    return {
        "product_code": profile.code,
        "label": info.label if info is not None else None,
        "programme_kind": profile.programme_kind,
        "climate_bounds": list(profile.climate_bounds),
        "max_limit_bounds": list(profile.max_limit_bounds),
        "boost_bounds": list(profile.boost_bounds),
        "prog_bounds": (
            {name: list(value) for name, value in bounds.items()} if bounds else None
        ),
        "step_c": caps.profile.limits.setpoint_step_c,
    }


def _default_account_file() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "smartbox-app" / "account.json"


def _default_token_cache(
    api_name: str, serial_id: str, username: str, api_host: str
) -> FileTokenCache:
    return FileTokenCache(
        default_cache_path(api_name, serial_id, username, api_host),
        account=account_stamp(api_name, serial_id, username, api_host),
    )
