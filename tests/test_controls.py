"""The capability-driven controls and schedule shapes.

One synthetic node per product family keeps the app surface honest: every
control names a supported write and every schedule shape matches the profile
kind the library resolved.
"""

from __future__ import annotations

from smartbox.core import NodeState
from smartbox.device import NodeFacts, controller_for

from smartbox_app.controls import (
    NodePrefs,
    build_controls,
    build_schedule,
    capabilities_for,
)
from smartbox_app.writes import node_units, setpoint_bounds


def _build(
    facts: NodeFacts,
    state: NodeState,
    *,
    units: str = "C",
    prefs: NodePrefs | None = None,
):
    caps = controller_for(facts).capabilities(facts)
    controls = build_controls(facts, caps, units=units, prefs=prefs)
    return controls, caps


def _ids(controls: list[dict[str, object]]) -> list[str]:
    return [str(control["id"]) for control in controls]


def _controls_for(code: str, status: dict[str, object], setup: dict[str, object]):
    facts = NodeFacts("htr", f"00{code}", status=status, setup=setup)
    state = NodeState(status=dict(status), setup=dict(setup))
    return _build(facts, state)


def test_heater_settings_cover_every_supported_setting():
    controls, _caps = _controls_for(
        "02",
        {"units": "C", "mode": "manual", "locked": False},
        {
            "control_mode": 2,
            "priority": "low",
            "away_offset": "2.0",
            "max_stemp_limit": "24.0",
            "window_mode_enabled": True,
            "true_radiant_enabled": False,
            "modified_auto_span": 6,
            "factory_options": {
                "window_mode_available": True,
                "true_radiant_available": True,
            },
        },
    )
    ids = _ids(controls)
    for ident in (
        "mode",
        "control_mode",
        "priority",
        "away_offset",
        "max_limit",
        "window_mode",
        "true_radiant",
    ):
        assert ident in ids


def test_heater_flags_and_legacy_boost_parameters():
    controls, _caps = _controls_for(
        "1A",
        {"units": "C", "mode": "manual", "easy": False, "runback": True},
        {},
    )
    ids = _ids(controls)
    assert "easy" in ids
    assert "runback" in ids
    assert "boost_temp" in ids
    assert "boost_time" in ids
    boost_time = next(item for item in controls if item["id"] == "boost_time")
    assert boost_time["action"] == "set_boost_time"


def test_htr_mod_mode_offers_its_extra_modes():
    facts = NodeFacts(
        "htr_mod",
        "00FF",
        status={"units": "C", "on": True, "mode": "manual", "selected_temp": "eco"},
    )
    state = NodeState(status=dict(facts.status))
    controls, _caps = _build(facts, state)
    mode = next(item for item in controls if item["id"] == "mode")
    values = [option["value"] for option in mode["options"]]
    assert values == ["off", "auto", "manual", "self_learn", "presence"]
    assert mode["value"] == "manual"
    assert mode["action"] == "set_mode"


def test_storage_controls_and_charging_schedule():
    setup = {"factory_options": {"ui_mode": 2}}
    facts = NodeFacts(
        "acm",
        "0014",
        status={"units": "C", "mode": "off", "target_charge_per": 0},
        setup=setup,
    )
    state = NodeState(
        status=dict(facts.status),
        setup=setup,
        prog={"0": [0] * 24},
    )
    controls, caps = _build(facts, state)
    ids = _ids(controls)
    assert "mode" in ids
    assert "storage_ui_mode" in ids
    assert "target_charge" in ids
    mode = next(item for item in controls if item["id"] == "mode")
    assert mode["action"] == "set_storage_intent"
    schedule = build_schedule(facts, caps, state)
    assert schedule["kind"] == "charging"


def test_thermostat_controls_and_segment_schedule():
    facts = NodeFacts(
        "thm",
        "0004",
        status={"units": "C", "mode": "auto", "stemp": "20.0"},
        setup={"anti_grippage": "on", "away_offset": "1.0"},
    )
    state = NodeState(
        status=dict(facts.status),
        setup=dict(facts.setup),
        prog={"0": [{"m": 480, "t": 20}, {"m": 1320, "t": 17}]},
    )
    controls, caps = _build(facts, state)
    ids = _ids(controls)
    assert "anti_grippage" in ids
    assert "away_offset" in ids
    schedule = build_schedule(facts, caps, state)
    assert schedule["kind"] == "thermostat"
    assert schedule["thermostat"]["0"][0] == {"m": 480, "t": 20}


def test_full_boost_exposes_mode_and_runback_parameters():
    status = {
        "units": "C",
        "mode": "manual",
        "boost_modes_available": ["temp_and_time", "runback", "advanced_slot"],
    }
    setup = {"factory_options": {"boost_config": 3}}
    facts = NodeFacts("htr", "0031", status=status, setup=setup)
    state = NodeState(status=dict(status), setup=setup)
    prefs = NodePrefs(boost_temp_c=22.0, runback_temp_c=18.0)
    controls, _caps = _build(facts, state, prefs=prefs)
    ids = _ids(controls)
    assert "boost_mode" in ids
    assert "boost_temp" in ids
    assert "boost_time" in ids
    assert "runback_temp" in ids
    assert "runback_time" in ids
    mode = next(item for item in controls if item["id"] == "boost_mode")
    assert mode["action"] == "set_boost_mode_pref"
    assert mode["value"] == "temp_and_time"
    boost_temp = next(item for item in controls if item["id"] == "boost_temp")
    assert boost_temp["value"] == 22.0
    runback_temp = next(item for item in controls if item["id"] == "runback_temp")
    assert runback_temp["value"] == 18.0


def test_full_boost_runback_defaults_to_the_device_value():
    status = {
        "units": "C",
        "mode": "manual",
        "boost_modes_available": ["temp_and_time", "runback", "advanced_slot"],
    }
    setup = {
        "factory_options": {"boost_config": 3},
        "extra_options": {"default_runback_temp": 18},
    }
    facts = NodeFacts("htr", "0031", status=status, setup=setup)
    state = NodeState(status=dict(status), setup=setup)
    controls, _caps = _build(facts, state, prefs=NodePrefs())
    runback_temp = next(item for item in controls if item["id"] == "runback_temp")
    assert runback_temp["value"] == 18.0


def test_profile_schedule_carries_the_week_and_resolution():
    facts = NodeFacts(
        "htr",
        "0002",
        status={"units": "C", "mode": "manual"},
        setup={"prog_resol": 1},
    )
    week = {"0": [0, 0, 1, 2] * 6}
    state = NodeState(status=dict(facts.status), setup=dict(facts.setup), prog=week)
    _controls, caps = _build(facts, state)
    schedule = build_schedule(facts, caps, state)
    assert schedule["kind"] == "profiles"
    assert schedule["profiles"] == ["frost", "eco", "comfort"]
    assert schedule["resolution"] == 1
    assert schedule["slots"] == 24
    assert schedule["week"]["0"][:4] == [0, 0, 1, 2]


def test_htr_mod_schedule_uses_the_controller_profile_order():
    facts = NodeFacts("htr_mod", "00FF", status={"units": "C"})
    state = NodeState(prog={"0": [0, 1, 2, 3] * 6})
    schedule = build_schedule(facts, capabilities_for(facts), state)
    assert schedule["kind"] == "profiles"
    assert schedule["profiles"] == ["off", "frost", "eco", "comfort"]
    assert schedule["week"]["0"][:4] == [0, 1, 2, 3]


def test_an_empty_programme_still_has_an_editor():
    facts = NodeFacts("htr", "0002", status={"units": "C"})
    schedule = build_schedule(facts, capabilities_for(facts), NodeState())
    assert schedule["kind"] == "profiles"
    assert schedule["week"] == {}


def test_stored_max_limit_clamps_the_setpoint_surface():
    facts = NodeFacts(
        "htr",
        "0002",
        status={"units": "C", "mode": "manual"},
        setup={"max_stemp_limit": "19.0"},
    )
    caps = capabilities_for(facts)
    assert caps.profile.climate_bounds == (1.0, 19.0)
    assert setpoint_bounds(facts, caps) == [1.0, 19.0]
    controls = build_controls(facts, caps, units="C")
    comfort = next(item for item in controls if item["id"] == "comf_temp")
    assert comfort["max"] == 19.0


def test_controls_use_discovery_when_the_live_shell_is_empty():
    facts = NodeFacts(
        "htr",
        "0002",
        status={"units": "C", "mode": "manual"},
        setup={"max_stemp_limit": "24.0", "power_limit": "3600", "away_offset": "2.0"},
    )
    controls = build_controls(facts, capabilities_for(facts), units="C")
    by_id = {item["id"]: item for item in controls}
    assert by_id["max_limit"]["value"] == 24.0
    assert by_id["node_power_limit"]["value"] == 3600
    assert by_id["away_offset"]["value"] == 2.0


def test_units_follow_the_merged_setup_slot():
    facts = NodeFacts(
        "htr",
        "0002",
        status={},
        setup={"units": "F"},
    )
    assert node_units(facts) == "F"


def test_setpoint_bounds_use_the_setup_unit_when_status_is_empty():
    facts = NodeFacts("htr", "0002", status={}, setup={"units": "F"})
    bounds = setpoint_bounds(facts, capabilities_for(facts))
    assert bounds == [34.0, 86.0]


def test_profile_temperature_controls_carry_the_payload_key():
    facts = NodeFacts(
        "htr",
        "0002",
        status={"units": "C", "mode": "manual"},
        setup={"max_stemp_limit": "24.0"},
    )
    controls = build_controls(facts, capabilities_for(facts), units="C")
    comfort = next(item for item in controls if item["id"] == "comf_temp")
    assert comfort["key"] == "comf_temp"


def test_fixed_frost_profile_is_not_editable():
    facts = NodeFacts("htr_mod", "00FF", status={"units": "C"})
    controls = build_controls(facts, capabilities_for(facts), units="C")
    assert not any(item["id"] == "ice_temp" for item in controls)
