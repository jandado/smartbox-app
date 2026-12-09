from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import aiohttp
import pytest

from smartbox_app.live import LoginError, WriteError
from smartbox_app.messages import Frame, SessionInfo, SessionSummary
from smartbox_app.server import create_app


class FakeLive:
    """The server surface a live source must provide."""

    def __init__(self) -> None:
        self.info = SessionInfo(
            app="smartbox-app test",
            library="smartbox test",
            started=datetime.now(UTC).isoformat(timespec="milliseconds"),
            reseller="helki",
            account="sha256:test",
            host="api.example.test",
            source="live",
        )
        self.frames = [
            Frame(
                seq=1,
                ts=datetime.now(UTC),
                direction="in",
                kind="update",
                dev_id="d1",
                path="htr/0/status",
                raw='{"event":"update"}',
            )
        ]
        self.authenticated = True
        self.writes_enabled = False
        self.last_account = {"api_name": "api", "username": "user@example.com"}

    @property
    def summary(self) -> SessionSummary:
        return SessionSummary(1, 0, 1, 0, "", "", 0.0)

    def state_record(self) -> dict[str, Any]:
        return {"type": "state", "payload": {"mode": "live", "devices": []}}

    def backlog(self, since: int = 0) -> list[Frame]:
        return [frame for frame in self.frames if frame.seq > since]

    async def subscribe(self, since: int = 0):
        for frame in self.frames:
            if frame.seq > since:
                yield frame

    async def close(self) -> None:
        return None

    async def arm(self, enabled: bool) -> bool:
        self.writes_enabled = enabled
        return enabled

    async def login(self, credentials) -> SessionInfo:
        if not credentials.username:
            raise LoginError("brand, email and password are required", status=401)
        self.last_login = credentials
        self.authenticated = True
        return self.info

    async def logout(self) -> None:
        self.authenticated = False

    async def write(self, **_kwargs) -> None:
        raise WriteError("writes are not armed for this session", status=403)


async def test_health_and_session(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))
    health = await (await client.get("/api/health")).json()
    assert health["ok"] is True
    assert health["mode"] == "live"
    assert health["frames"] == 1

    session = await (await client.get("/api/session")).json()
    assert session["reseller"] == "helki"
    assert session["authenticated"] is True
    assert session["summary"]["frames"] == 1


async def test_ws_streams_frames(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))
    async with client.ws_connect("/ws") as ws:
        hello = await ws.receive_json()
        assert hello["type"] == "session"
        message = await ws.receive_json()
        assert message["type"] == "backlog"
        assert len(message["frames"]) == 1
        assert message["frames"][0]["raw"] == '{"event":"update"}'
        assert message["frames"][0]["origin"]["dev_id"] == "d1"


async def test_state_and_export(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))
    state = await (await client.get("/api/state")).json()
    assert state["payload"]["mode"] == "live"

    export = await (await client.get("/api/export")).text()
    records = [json.loads(line) for line in export.splitlines()]
    assert records[0]["type"] == "session"
    assert records[1]["type"] == "frame"
    assert records[1]["raw"] == '{"event":"update"}'


async def test_token_guard(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, token="secret"))
    assert (await client.get("/api/health")).status == 401
    assert (await client.get("/api/health?t=secret")).status == 401

    assert (await client.get("/?t=secret")).status == 200
    assert (await client.get("/api/health")).status == 200


async def test_mutations_require_the_cookie_and_same_origin(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, token="secret"))
    assert (await client.post("/api/arm", json={"enabled": True})).status == 401

    await client.get("/?t=secret")
    assert (
        await client.post(
            "/api/arm",
            json={"enabled": True},
            headers={"Origin": "http://evil.example"},
        )
    ).status == 403

    origin = str(client.make_url("/")).rstrip("/")
    response = await client.post(
        "/api/arm", json={"enabled": True}, headers={"Origin": origin}
    )
    assert response.status == 200
    assert (await response.json())["writes_enabled"] is True


async def test_account_prefill_stays_out_of_the_record(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))

    health = await (await client.get("/api/health")).json()
    session = await (await client.get("/api/session")).json()
    export = await (await client.get("/api/export")).text()
    account = await (await client.get("/api/account")).json()

    assert "last_account" not in health
    assert "last_account" not in session
    assert "user@example.com" not in export
    assert account["last_account"]["username"] == "user@example.com"


def test_token_is_required_without_no_auth() -> None:
    with pytest.raises(ValueError, match="non-empty token"):
        create_app(source=FakeLive(), token="")


async def test_bootstrap_token_is_single_use(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(
        create_app(source=source, token="cookie", bootstrap="boot")
    )
    assert (await client.get("/?t=boot")).status == 200

    client.session.cookie_jar.clear()
    assert (await client.get("/?t=boot")).status == 403
    assert (await client.get("/api/health?t=cookie")).status == 401


async def test_head_does_not_consume_the_bootstrap_token(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(
        create_app(source=source, token="cookie", bootstrap="boot")
    )
    assert (await client.head("/?t=boot")).status == 403
    assert (await client.get("/?t=boot")).status == 200


async def test_cross_origin_socket_is_refused_even_in_no_auth(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))
    with pytest.raises(aiohttp.WSServerHandshakeError) as err:
        await client.ws_connect("/ws", headers={"Origin": "http://evil.example"})
    assert err.value.status == 403


async def test_host_header_must_name_a_known_host(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(
        create_app(
            source=source,
            no_auth=True,
            allowed_hosts=("127.0.0.1", "localhost"),
        )
    )
    assert (await client.get("/api/health")).status == 200
    refused = await client.get("/api/health", headers={"Host": "evil.example:8765"})
    assert refused.status == 403
    with pytest.raises(aiohttp.WSServerHandshakeError) as err:
        await client.ws_connect("/ws", headers={"Host": "evil.example:8765"})
    assert err.value.status == 403


async def test_bootstrap_cookie_outlives_the_browser_session(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(
        create_app(source=source, token="cookie", bootstrap="boot")
    )
    response = await client.get("/?t=boot", allow_redirects=False)
    assert response.status == 302
    cookie = response.headers["Set-Cookie"]
    assert "Max-Age=604800" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Strict" in cookie


async def test_arm_requires_a_real_boolean(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))
    refused = await client.post("/api/arm", json={"enabled": "false"})
    assert refused.status == 400
    assert source.writes_enabled is False
    armed = await client.post("/api/arm", json={"enabled": True})
    assert armed.status == 200
    assert (await armed.json())["writes_enabled"] is True


async def test_login_and_write_errors_keep_the_json_contract(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))
    ok = await client.post(
        "/api/login",
        json={"api_name": "api", "username": "user@example.com", "password": "x"},
    )
    assert ok.status == 200
    assert source.last_login.username == "user@example.com"

    bad = await client.post(
        "/api/login", json={"api_name": "api", "username": "", "password": ""}
    )
    assert bad.status == 401
    assert "error" in await bad.json()

    refused = await client.post(
        "/api/write",
        json={
            "dev_id": "d1",
            "key": "htr/0",
            "action": "set_power_limit",
            "value": 1000,
        },
    )
    assert refused.status == 403
    assert "writes are not armed" in (await refused.json())["error"]

    malformed = await client.post("/api/write", data="not json")
    assert malformed.status == 400


async def test_origin_guard_reads_fetch_metadata_and_referer(aiohttp_client):
    source = FakeLive()
    client = await aiohttp_client(create_app(source=source, no_auth=True))
    origin = str(client.make_url("/")).rstrip("/")

    cross = await client.post(
        "/api/arm",
        json={"enabled": True},
        headers={"Sec-Fetch-Site": "cross-site", "Origin": origin},
    )
    assert cross.status == 403
    assert source.writes_enabled is False

    referer = await client.post(
        "/api/arm", json={"enabled": True}, headers={"Referer": f"{origin}/"}
    )
    assert referer.status == 200
    assert source.writes_enabled is True
