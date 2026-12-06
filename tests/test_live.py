from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from smartbox.device import NodeFacts
from smartbox.protocol import NodeRef
from smartbox.session import DeviceCatalog, DeviceEntry, Exchange, SessionWrites

from smartbox_app.controls import NodePrefs
from smartbox_app.live import Credentials, LiveSource, WriteError
from smartbox_app.messages import REDACTED
from smartbox_app.writes import write_node


class RecordingEngine:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def node(self, _dev_id: str, _key: str):
        return None

    def __getattr__(self, name: str):
        async def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return record


class FakeSession:
    def __init__(self, write_error: Exception | None = None) -> None:
        self.catalog = DeviceCatalog(
            devices=(
                DeviceEntry(
                    dev_id="d1",
                    home_id="h1",
                    name="Garage",
                    model_id=None,
                    sw_version=None,
                    serial_number=None,
                ),
            )
        )
        self.engine = RecordingEngine()
        self.writes = SessionWrites(
            self.engine,  # type: ignore[arg-type]
            facts_for=self.facts,
        )
        self.write_error = write_error
        self.closed = False
        self.token_expiry = None
        self.token_origin = None
        self.deadlines = ()
        self.feed = SimpleNamespace(facts={})
        self.world = SimpleNamespace(devices={})
        self.transport_facts = {}

    def resume(self) -> None:
        return None

    def device(self, dev_id: str):
        return object() if dev_id == "d1" else None

    def node(self, dev_id: str, key: str):
        return SimpleNamespace(status={"units": "C"})

    def facts(self, dev_id: str, key: str):
        return NodeFacts(
            "htr",
            "0002",
            setup={
                "priority": "low",
                "away_offset": "2.0",
                "max_stemp_limit": "24.0",
                "true_radiant_enabled": True,
                "window_mode_enabled": True,
                "factory_options": {
                    "window_mode_available": True,
                    "true_radiant_available": True,
                },
            },
        )

    async def close(self) -> None:
        self.closed = True


class HtrModSession(FakeSession):
    """A synthetic htr_mod node whose profile lives in status."""

    def __init__(self) -> None:
        super().__init__()
        self.status = {
            "units": "C",
            "mode": "manual",
            "on": True,
            "selected_temp": "comfort",
            "comfort_temp": "21.0",
            "eco_offset": "4.0",
        }

    def node(self, dev_id: str, key: str):
        return SimpleNamespace(status=dict(self.status), setup={})

    def facts(self, dev_id: str, key: str):
        return NodeFacts("htr_mod", "00FF", status=dict(self.status))


class FullBoostSession(FakeSession):
    """A synthetic FULL-boost controller (per-activation parameters)."""

    def __init__(self) -> None:
        super().__init__()
        self.status = {
            "units": "C",
            "mode": "manual",
            "boost_modes_available": ["temp_and_time", "runback", "advanced_slot"],
        }
        self.setup = {"factory_options": {"boost_config": 3}}

    def node(self, dev_id: str, key: str):
        return SimpleNamespace(
            status=dict(self.status),
            setup=dict(self.setup),
            version={},
            prog=None,
        )

    def facts(self, dev_id: str, key: str):
        return NodeFacts(
            "htr", "0031", status=dict(self.status), setup=dict(self.setup)
        )


@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


class ShellSession(FakeSession):
    """A discovered node whose live status/setup slots are still empty."""

    def __init__(self, *, status=None, setup=None) -> None:
        super().__init__()
        self.discovered_status = status or {
            "units": "C",
            "mode": "auto",
            "stemp": "20.0",
        }
        self.discovered_setup = setup or {"modified_auto_span": 6}

    def node(self, dev_id: str, key: str):
        return SimpleNamespace(status={}, setup={})

    def facts(self, dev_id: str, key: str):
        return NodeFacts(
            "htr",
            "0002",
            status=dict(self.discovered_status),
            setup=dict(self.discovered_setup),
        )


def _source(session: FakeSession | None = None):
    session = session or FakeSession()
    source = LiveSource(session_factory=lambda **kwargs: _return(session))
    return source, session


async def _return(value):
    return value


async def test_login_uses_connect_and_the_session_catalog():
    source, _session = _source()
    info = await source.login(Credentials("api", "user@example.com", "s3cret"))
    assert info.reseller == "Helki"
    assert info.source == "live"
    assert source.authenticated is True
    assert source._device_names == {"d1": "Garage"}
    await source.close()


async def test_login_wires_the_observers_and_redacts_at_capture():
    session = FakeSession()
    captured: dict[str, object] = {}

    async def factory(**kwargs):
        captured.update(kwargs)
        return session

    source = LiveSource(session_factory=factory)
    await source.login(Credentials("api", "user@example.com", "s3cret"))
    assert captured["on_raw_frame"] == source._on_raw_frame
    assert captured["on_exchange"] == source._on_exchange
    assert callable(captured["on_grant"])

    raw = json.dumps(
        {
            "event": "update",
            "devid": "d1",
            "data": {
                "path": "/htr/0/status",
                "body": {"refresh_token": "secret-token", "serial_id": "SN1234567890"},
            },
        }
    )
    await captured["on_raw_frame"](raw)  # type: ignore[operator]
    frame = source.frames[0]
    assert frame.body["refresh_token"] == REDACTED
    assert frame.body["serial_id"].startswith("hmac-sha256:")
    assert "secret-token" not in frame.raw
    assert "SN1234567890" not in frame.raw
    assert frame.body["serial_id"] in frame.raw
    await source.close()


async def test_raw_frames_keep_literal_text_including_malformed():
    source, _session = _source()
    malformed = "{not json"
    update = json.dumps(
        {
            "event": "update",
            "devid": "d1",
            "data": {"path": "/htr/0/status", "body": {"stemp": "21.0"}},
        }
    )
    snapshot = json.dumps({"event": "all_data", "data": []})

    await source._on_raw_frame(malformed)
    await source._on_raw_frame(update)
    await source._on_raw_frame(snapshot)

    assert [frame.raw for frame in source.frames] == [malformed, update, snapshot]
    assert [frame.kind for frame in source.frames] == [
        "malformed",
        "update",
        "snapshot",
    ]
    assert source.frames[1].dev_id == "d1"
    assert source.frames[1].path == "/htr/0/status"
    assert source.frames[1].body == {"stemp": "21.0"}


async def test_rest_exchange_records_request_response_and_error():
    source, _session = _source()

    await source._on_exchange(
        Exchange(
            method="get_node_status",
            path="devs/d1/htr/0/status",
            request=(),
            response={"stemp": "21.0"},
            error=None,
            elapsed_ms=4.0,
        )
    )
    frame = source.frames[0]
    assert frame.channel == "rest"
    assert frame.dev_id == "d1"
    assert json.loads(frame.raw or "{}")["response"] == {"stemp": "21.0"}


async def test_writes_are_off_until_armed_and_validate():
    source, session = _source()
    await source.login(Credentials("api", "user@example.com", "x"))
    with pytest.raises(WriteError, match="not armed"):
        await source.write("d1", "htr/0", "set_setpoint", 21.0)
    await source.arm(True)
    with pytest.raises(WriteError, match="unknown action"):
        await source.write("d1", "htr/0", "drop_table", None)
    with pytest.raises(WriteError, match="setpoint must be"):
        await source.write("d1", "htr/0", "set_setpoint", {"nope": 1})
    assert session.engine.calls == []
    await source.close()


async def test_setting_writes_are_allow_listed_and_mapped():
    source, session = _source()
    await source.login(Credentials("api", "user@example.com", "x"))
    await source.arm(True)

    await source.write("d1", "htr/0", "set_priority", "high")
    await source.write("d1", "htr/0", "set_true_radiant", True)
    await source.write("d1", "htr/0", "set_away_offset", 2.5)
    await source.write("d1", "htr/0", "set_window_mode", True)
    await source.write("d1", "htr/0", "set_max_stemp_limit", 25.0)

    names = [name for name, _args, _kwargs in session.engine.calls]
    assert names == [
        "set_priority",
        "set_true_radiant",
        "set_away_offset",
        "set_window_mode",
        "set_max_stemp_limit",
    ]
    assert session.engine.calls[0][1][2] == "high"
    assert session.engine.calls[1][1][2] is True
    assert session.engine.calls[2][1][2] == 2.5
    assert session.engine.calls[4][1][2:] == (25.0, "C")

    with pytest.raises(WriteError, match="priority"):
        await source.write("d1", "htr/0", "set_priority", "urgent")
    with pytest.raises(WriteError, match="away offset"):
        await source.write("d1", "htr/0", "set_away_offset", -1)
    with pytest.raises(WriteError, match="max limit"):
        await source.write("d1", "htr/0", "set_max_stemp_limit", 40)
    await source.close()


async def test_max_limit_zero_writes_the_disable_sentinel():
    source, session = _source()
    await source.login(Credentials("api", "user@example.com", "x"))
    await source.arm(True)

    await source.write("d1", "htr/0", "set_max_stemp_limit", 0)

    _name, args, kwargs = session.engine.calls[0]
    assert args[2:] == (None, "C")
    assert kwargs["bounds_c"]["comf_temp"] == (1.0, 30.0)
    assert kwargs["offset_c"] == 0.5
    await source.close()


async def test_exchange_record_is_json_serializable():
    source, _session = _source()
    await source._on_exchange(
        Exchange(
            method="get_node_status",
            path="devs/d1/htr/0/status",
            request=("d1", NodeRef("htr", "0")),
            response={"stemp": "21.0"},
            error=None,
            elapsed_ms=1.0,
        )
    )
    json.dumps(source.frames[0].to_record())


async def test_htr_mod_setpoint_and_mode_use_the_status_write():
    session = HtrModSession()
    source = LiveSource(session_factory=lambda **kwargs: _return(session))
    await source.login(Credentials("api", "user@example.com", "x"))
    await source.arm(True)

    await source.write("d1", "htr/0", "set_setpoint", 20.5)
    await source.write("d1", "htr/0", "set_mode", "off")

    first, second = session.engine.calls
    assert first[0] == "set_htr_mod_status"
    assert first[2]["mode"] == "manual"
    assert first[2]["selected_temp"] == "comfort"
    assert first[2]["comfort_temp"] == 21.0
    assert second[0] == "set_htr_mod_status"
    assert second[2]["on"] is False
    await source.close()


async def test_schedule_validation_uses_the_controller_profiles():
    source, session = _source(HtrModSession())
    await source.login(Credentials("api", "user@example.com", "s3cret"))
    await source.arm(True)

    with pytest.raises(WriteError, match="24 or 48"):
        await source.write("d1", "htr_mod/0", "set_schedule", {"0": [4]})
    await source.write("d1", "htr_mod/0", "set_schedule", {"0": [0, 1, 2, 3] * 6})
    assert session.engine.calls[-1][0] == "set_prog"

    source, session = _source(ShellSession())
    await source.login(Credentials("api", "user@example.com", "s3cret"))
    await source.arm(True)
    with pytest.raises(WriteError, match="0..2"):
        await source.write("d1", "htr/0", "set_schedule", {"0": [3] * 24})


async def test_a_discovered_auto_node_engages_modified_auto():
    source, session = _source(ShellSession())
    await source.login(Credentials("api", "user@example.com", "s3cret"))
    await source.arm(True)

    await source.write("d1", "htr/0", "set_setpoint", 21)
    assert session.engine.calls[-1][0] == "engage_modified_auto"


async def test_programme_temperatures_use_the_discovered_units_and_ceiling():
    source, session = _source(
        ShellSession(
            status={"units": "F"},
            setup={"units": "F", "max_stemp_limit": "24.0"},
        )
    )
    await source.login(Credentials("api", "user@example.com", "s3cret"))
    await source.arm(True)

    await source.write(
        "d1", "htr/0", "set_prog_temp", {"key": "comf_temp", "value": 70}
    )
    _name, _args, kwargs = session.engine.calls[-1]
    assert kwargs["units"] == "F"
    assert kwargs["bounds_c"]["comf_temp"][1] == 24.0


async def test_a_setpoint_in_auto_engages_modified_auto():
    class AutoSession(FakeSession):
        def node(self, dev_id: str, key: str):
            return SimpleNamespace(
                status={"units": "C", "mode": "auto", "stemp": "20.0"},
                setup={"modified_auto_span": 6},
            )

        def facts(self, dev_id: str, key: str):
            return NodeFacts(
                "htr",
                "0002",
                status={"units": "C", "mode": "auto", "stemp": "20.0"},
                setup={"modified_auto_span": 6},
            )

    session = AutoSession()
    source = LiveSource(session_factory=lambda **kwargs: _return(session))
    await source.login(Credentials("api", "user@example.com", "x"))
    await source.arm(True)

    await source.write("d1", "htr/0", "set_setpoint", 21.0)

    assert session.engine.calls[0][0] == "engage_modified_auto"
    assert session.engine.calls[0][1][2:] == (21.0, "C")
    await source.close()


async def test_full_boost_activation_uses_the_stored_parameters():
    session = FullBoostSession()
    source = LiveSource(session_factory=lambda **kwargs: _return(session))
    await source.login(Credentials("api", "user@example.com", "x"))
    await source.arm(True)
    ref = "htr/0"

    await source.write("d1", ref, "set_boost_temp", 22.0)
    await source.write("d1", ref, "set_boost_time", 120)
    await source.write("d1", ref, "set_runback_temp", 18.0)
    await source.write("d1", ref, "set_runback_time", 60)
    await source.write("d1", ref, "set_boost_mode_pref", "runback")
    assert session.engine.calls == []

    await source.write("d1", ref, "set_boost", True)

    name, _args, kwargs = session.engine.calls[0]
    assert name == "set_boost_mode"
    assert kwargs == {
        "active": True,
        "mode": "runback",
        "temperature": 18.0,
        "time_minutes": 60,
    }
    await source.close()


async def test_selected_fixed_time_boost_keeps_its_own_mode():
    session = FullBoostSession()
    source = LiveSource(session_factory=lambda **kwargs: _return(session))
    await source.login(Credentials("api", "user@example.com", "x"))
    await source.arm(True)

    await source.write("d1", "htr/0", "set_boost_mode_pref", "max_temp_fixed_time")
    await source.write("d1", "htr/0", "set_boost", True)

    name, _args, kwargs = session.engine.calls[0]
    assert name == "set_boost_mode"
    assert kwargs == {
        "active": True,
        "mode": "max_temp_fixed_time",
        "temperature": None,
        "time_minutes": None,
    }
    await source.close()


async def test_summary_keeps_totals_past_the_buffer():
    source, _session = _source()
    await source.login(Credentials("api", "user@example.com", "s3cret"))
    for _ in range(2005):
        source._add_frame(direction="in", kind="update", raw="{}")
    summary = source.summary
    assert summary.frames == 2005
    assert summary.inbound == 2005
    assert len(source.frames) == 2000


async def test_write_node_runs_directly_without_live_source_lifecycle():
    session = FakeSession()
    facts = NodeFacts(
        "htr",
        "01320000",
        status={},
        setup={
            "units": "F",
            "factory_options": {"boost_config": 2},
            "extra_options": {"version": 2},
        },
    )
    await write_node(
        session,  # type: ignore[arg-type]
        "d1",
        "htr/0",
        "set_boost_temp",
        70.0,
        facts=facts,
        prefs=NodePrefs(),
    )
    assert session.engine.calls == [
        ("set_extra_options", ("d1", NodeRef("htr", "0"), {"boost_temp": "21.0"}), {})
    ]


class EmptyCache:
    async def async_load(self):
        return None

    async def async_save(self, *_args, **_kwargs):
        return None

    async def async_clear(self):
        return None


async def test_resume_without_a_token_does_not_try_a_password(tmp_path):
    account = tmp_path / "account.json"
    account.write_text(
        json.dumps({"api_name": "api", "username": "user@example.com"}),
        encoding="utf-8",
    )
    called = False

    async def factory(**_kwargs):
        nonlocal called
        called = True
        return FakeSession()

    source = LiveSource(
        session_factory=factory,
        account_file=account,
        token_cache_factory=lambda *_args: EmptyCache(),
    )
    assert await source.resume() is False
    assert called is False
    assert source.last_account == {
        "api_name": "api",
        "username": "user@example.com",
    }


async def test_concurrent_logins_are_serialized():
    async def factory(**_kwargs):
        await asyncio.sleep(0.05)
        return FakeSession()

    source = LiveSource(session_factory=factory)
    results = await asyncio.gather(
        source.login(Credentials("api", "user@example.com", "one")),
        source.login(Credentials("api", "user@example.com", "two")),
        return_exceptions=True,
    )
    errors = [item for item in results if isinstance(item, Exception)]
    assert len(errors) == 1
    assert getattr(errors[0], "status", None) == 409
    assert source.authenticated is True
    await source.close()


async def test_state_keeps_the_last_device_tree_for_a_late_reload():
    source, session = _source()
    source._session = session
    source.authenticated = True
    homes = [{"name": "Home", "devs": [{"dev_id": "d1", "name": "Garage"}]}]
    await source._on_exchange(
        Exchange(
            method="get_devices",
            path="get_devices",
            request=(),
            response=homes,
            error=None,
            elapsed_ms=3.0,
        )
    )
    payload = source.state_record()["payload"]
    assert payload["homes"] == homes
