"""Capability-driven controls for the node page.

The app renders one control per entry in ``controls``; the server decides which
settings a product exposes and how each value is shaped. Every record names the
named write action it uses, so the browser never builds a wire path.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace

from smartbox.core import NodeState
from smartbox.device import (
    AWAY_OFFSET_BOUNDS_C,
    AWAY_OFFSET_BOUNDS_F,
    BOOST_TIME_MIN,
    BOOST_TIME_STEP,
    RUNBACK_TIME_DEFAULT,
    RUNBACK_TIME_STEP,
    Capabilities,
    NodeFacts,
    NodeView,
    available_modes,
    check_boost_mode,
    check_charging_schedule,
    check_control_mode,
    check_easy,
    check_node_power_limit,
    check_prog_temps,
    check_runback,
    check_storage_ui_mode,
    control_mode_choices,
    controller_for,
    current_mode,
    is_thermostat_surface,
    resolve_stored_profile,
    runback_max_minutes,
)
from smartbox.device.capabilities import check_target_charge
from smartbox.protocol import VALID_PRIORITIES, celsius_to_node_units

from .limits import POWER_LIMIT_MAX

_PROG_DAY_KEYS = ("0", "1", "2", "3", "4", "5", "6")

_BOOST_MODE_LABELS = {
    "temp_and_time": "temperature & time",
    "max_temp_fixed_time": "fixed time",
    "advanced_slot": "next schedule slot",
    "runback": "runback",
}


@dataclass
class NodePrefs:
    """Values the app remembers for activation-only controllers.

    Full-boost controllers take temperature and duration per activation, so
    these live in the app (like the integration's boost prefs) and are only
    sent when the user activates a mode.
    """

    boost_mode: str | None = None
    boost_temp_c: float | None = None
    boost_time: int | None = None
    runback_temp_c: float | None = None
    runback_time: int | None = None


def capabilities_for(facts: NodeFacts) -> Capabilities:
    """Capabilities with the setup's stored max-stemp ceiling applied."""
    caps = controller_for(facts).capabilities(facts)
    return replace(
        caps,
        profile=resolve_stored_profile(
            facts.node_type, facts.pid, facts.fw_version, facts.setup.raw
        ),
    )


def merged_state(state: NodeState | None, facts: NodeFacts) -> NodeState:
    """A node view whose slots follow the discovery/live precedence rule."""
    return NodeState(
        status=dict(facts.status),
        setup=dict(facts.setup.raw),
        prog=getattr(state, "prog", None),
        version=getattr(state, "version", None),
        revision=getattr(state, "revision", 0),
        available=getattr(state, "available", None),
    )


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    if not math.isfinite(number):
        return None
    return number


def _control(
    ident: str,
    label: str,
    kind: str,
    action: str,
    value: object,
    **extra: object,
) -> dict[str, object]:
    record: dict[str, object] = {
        "id": ident,
        "label": label,
        "kind": kind,
        "action": action,
        "value": value,
    }
    record.update({key: item for key, item in extra.items() if item is not None})
    return record


def _options(pairs: tuple[tuple[str, object], ...]) -> list[dict[str, object]]:
    return [{"label": label, "value": value} for label, value in pairs]


def _unit_bounds(bounds_c: tuple[float, float], units: str) -> tuple[float, float]:
    """Convert a Celsius range into the node's display units."""
    if units == "F":
        return (
            celsius_to_node_units(bounds_c[0], "F"),
            celsius_to_node_units(bounds_c[1], "F"),
        )
    return bounds_c


def _status_mode(facts: NodeFacts, status: Mapping[str, object]) -> str | None:
    """Return the mode the generic mode control should show as selected."""
    value = status.get("mode")
    if facts.is_htr_mod:
        if status.get("on") is False:
            return "off"
        return value if isinstance(value, str) else None
    if not isinstance(value, str):
        return None
    if value in ("manual", "heat", "easy", "setback"):
        return "manual"
    if value in ("auto", "modified_auto", "self_learn", "presence"):
        return "auto"
    return value


def _mode_control(
    facts: NodeFacts,
    status: Mapping[str, object],
    setup: Mapping[str, object],
) -> dict[str, object] | None:
    if facts.node_type == "pmo":
        return None
    if facts.node_type == "acm":
        modes = available_modes(facts.node_type, facts.pid, setup)
        if not modes:
            return None
        value = current_mode(facts.node_type, facts.pid, setup, status)
        return _control(
            "mode",
            "mode",
            "select",
            "set_storage_intent",
            value.value if value is not None else None,
            group="control",
            options=_options(tuple((mode.value, mode.value) for mode in modes)),
        )
    options = [("off", "off"), ("auto", "auto"), ("manual", "manual")]
    if facts.is_htr_mod:
        options.extend((("self learn", "self_learn"), ("presence", "presence")))
    return _control(
        "mode",
        "mode",
        "select",
        "set_mode",
        _status_mode(facts, status),
        group="control",
        options=_options(tuple(options)),
    )


def _control_mode_control(
    facts: NodeFacts,
    setup: Mapping[str, object],
    units: str,
) -> dict[str, object] | None:
    if not check_control_mode(facts).ok:
        return None
    choices = control_mode_choices(facts.pid, facts.node_type, setup, units)
    if not choices:
        return None
    stored = setup.get("control_mode")
    value = stored if isinstance(stored, int) and not isinstance(stored, bool) else None
    return _control(
        "control_mode",
        "control mode",
        "select",
        "set_control_mode",
        value,
        group="settings",
        options=_options(tuple((label, index) for label, index in choices)),
    )


def _priority_control(
    caps: Capabilities, setup: Mapping[str, object]
) -> dict[str, object] | None:
    if not caps.settings.priority:
        return None
    stored = setup.get("priority")
    return _control(
        "priority",
        "priority",
        "select",
        "set_priority",
        stored if isinstance(stored, str) else None,
        group="settings",
        options=_options(tuple((value, value) for value in VALID_PRIORITIES)),
    )


def _duty_limit_control(
    caps: Capabilities,
) -> dict[str, object] | None:
    if not caps.settings.duty_limit or not caps.settings.duty_limit_options:
        return None
    return _control(
        "duty_limit",
        "duty limit",
        "select",
        "set_duty_limit",
        caps.settings.duty_limit_value,
        group="settings",
        options=_options(caps.settings.duty_limit_options),
    )


def away_offset_bounds(units: str) -> tuple[float, float, float]:
    """Return ``(min, max, step)`` for away offset in the node's scale."""
    return AWAY_OFFSET_BOUNDS_F if units == "F" else AWAY_OFFSET_BOUNDS_C


def _away_offset_control(
    caps: Capabilities, setup: Mapping[str, object], units: str
) -> dict[str, object] | None:
    if not caps.settings.away_offset:
        return None
    value = _number(setup.get("away_offset"))
    low, high, step = away_offset_bounds(units)
    return _control(
        "away_offset",
        "away offset",
        "number",
        "set_away_offset",
        value if value is not None else 0.0,
        group="settings",
        min=low,
        max=high,
        step=step,
        unit="°",
    )


def _max_limit_control(
    caps: Capabilities, setup: Mapping[str, object], units: str
) -> dict[str, object] | None:
    if not caps.settings.max_temp_limit:
        return None
    value_c = _number(setup.get("max_stemp_limit"))
    value = (
        celsius_to_node_units(value_c, units)
        if value_c is not None and value_c > 0
        else 0
    )
    low, high = _unit_bounds(caps.profile.max_limit_bounds, units)
    return _control(
        "max_limit",
        "max limit",
        "number",
        "set_max_stemp_limit",
        value,
        group="settings",
        min=low,
        max=high,
        step=1.0,
        unit="°",
        off_value=0,
        off_label="off",
    )


def _toggle(
    ident: str,
    label: str,
    action: str,
    value: object,
    group: str = "settings",
) -> dict[str, object]:
    return _control(ident, label, "toggle", action, bool(value), group=group)


def _easy_runback_controls(
    facts: NodeFacts,
    status: Mapping[str, object],
    setup: Mapping[str, object],
) -> list[dict[str, object]]:
    controls: list[dict[str, object]] = []
    if check_easy(facts).ok:
        controls.append(_toggle("easy", "easy", "set_easy", status.get("easy") is True))
    if check_runback(facts).ok:
        controls.append(
            _toggle("runback", "runback", "set_runback", status.get("runback") is True)
        )
    if is_thermostat_surface(facts.node_type, facts.pid) and "anti_grippage" in setup:
        controls.append(
            _toggle(
                "anti_grippage",
                "anti-grippage",
                "set_anti_grippage",
                setup.get("anti_grippage") in ("on", True),
            )
        )
    return controls


def _node_power_control(facts: NodeFacts, view: NodeView) -> dict[str, object] | None:
    if not check_node_power_limit(facts).ok:
        return None
    value = view.power_limit()
    return _control(
        "node_power_limit",
        "node power limit",
        "number",
        "set_node_power_limit",
        value if value is not None else 0,
        group="settings",
        min=0,
        max=POWER_LIMIT_MAX,
        step=100,
        unit="W",
        off_value=0,
        off_label="off",
    )


def _lock_mode_control(
    caps: Capabilities, status: Mapping[str, object]
) -> dict[str, object] | None:
    if caps.lock.kind != "int":
        return None
    value = status.get("locked")
    return _control(
        "lock_mode",
        "lock mode",
        "select",
        "set_lock_mode",
        value if isinstance(value, int) and not isinstance(value, bool) else 0,
        group="settings",
        options=_options((("off", 0), ("local lock", 1), ("remote lock", 2))),
    )


def _storage_controls(
    facts: NodeFacts,
    caps: Capabilities,
    status: Mapping[str, object],
    setup: Mapping[str, object],
) -> list[dict[str, object]]:
    controls: list[dict[str, object]] = []
    if check_storage_ui_mode(facts).ok and caps.storage.ui_modes:
        controls.append(
            _control(
                "storage_ui_mode",
                "storage UI mode",
                "select",
                "set_storage_ui_mode",
                caps.storage.ui_mode,
                group="storage",
                options=_options(
                    tuple((label, index) for label, index in caps.storage.ui_modes)
                ),
            )
        )
    if check_target_charge(facts, 100).ok:
        target = status.get("target_charge_per")
        controls.append(
            _control(
                "target_charge",
                "target charge",
                "select",
                "set_target_charge",
                target
                if isinstance(target, int) and not isinstance(target, bool)
                else None,
                group="storage",
                options=_options((("off", 0), ("on", 100))),
            )
        )
    return controls


def _pref_temperature(prefs: NodePrefs, attribute: str, units: str) -> float | None:
    value = getattr(prefs, attribute)
    if value is None:
        return None
    return celsius_to_node_units(value, units)


def _offered_boost_modes(
    facts: NodeFacts,
    runback_available: bool,
    advertised: tuple[str, ...],
) -> list[tuple[str, str]]:
    return [
        (_BOOST_MODE_LABELS.get(mode, mode), mode)
        for mode in ("temp_and_time", "advanced_slot", "runback", "max_temp_fixed_time")
        if check_boost_mode(facts, mode).ok
        and (mode != "runback" or runback_available)
        and (not advertised or mode in advertised)
    ]


def _boost_controls(
    facts: NodeFacts,
    caps: Capabilities,
    view: NodeView,
    status: Mapping[str, object],
    units: str,
    prefs: NodePrefs,
) -> list[dict[str, object]]:
    if not caps.boost.available:
        return []
    controller = controller_for(facts)
    boost = controller.boost_options(facts, status)
    controls: list[dict[str, object]] = []
    offered = (
        _offered_boost_modes(facts, boost.runback_params, boost.modes)
        if boost.path == "mode"
        else []
    )
    if len(offered) > 1:
        selected = prefs.boost_mode or boost.activation_mode
        if selected not in {mode for _label, mode in offered}:
            selected = offered[0][1]
        controls.append(
            _control(
                "boost_mode",
                "boost mode",
                "select",
                "set_boost_mode_pref",
                selected,
                group="boost",
                options=_options(tuple(offered)),
            )
        )
    temperature, minutes = view.boost_params()
    if boost.params:
        temp_low, temp_high = _unit_bounds(caps.profile.boost_bounds, units)
        stored = _pref_temperature(prefs, "boost_temp_c", units)
        controls.append(
            _control(
                "boost_temp",
                "boost temperature",
                "number",
                "set_boost_temp",
                stored if stored is not None else (temperature or temp_low),
                group="boost",
                min=temp_low,
                max=temp_high,
                step=1.0 if units == "F" else 0.5,
                unit="°",
            )
        )
        controls.append(
            _control(
                "boost_time",
                "boost duration",
                "number",
                "set_boost_time",
                prefs.boost_time or minutes or BOOST_TIME_MIN,
                group="boost",
                min=BOOST_TIME_MIN,
                max=caps.profile.limits.boost_max_minutes,
                step=BOOST_TIME_STEP,
                unit=" min",
            )
        )
    temperature, minutes = view.runback_params()
    if boost.runback_params:
        low, high = view.runback_limits()
        if low is None or high is None:
            low, high = _unit_bounds(
                (caps.profile.limits.min_c, caps.profile.limits.max_c), units
            )
        stored = _pref_temperature(prefs, "runback_temp_c", units)
        controls.append(
            _control(
                "runback_temp",
                "runback temperature",
                "number",
                "set_runback_temp",
                stored
                if stored is not None
                else (temperature if temperature is not None else low),
                group="boost",
                min=low,
                max=high,
                step=1.0 if units == "F" else 0.5,
                unit="°",
            )
        )
        controls.append(
            _control(
                "runback_time",
                "runback duration",
                "number",
                "set_runback_time",
                prefs.runback_time or RUNBACK_TIME_DEFAULT,
                group="boost",
                min=RUNBACK_TIME_DEFAULT,
                max=runback_max_minutes(facts),
                step=RUNBACK_TIME_STEP,
                unit=" min",
            )
        )
    return controls


def _profile_temp_controls(
    facts: NodeFacts,
    caps: Capabilities,
    status: Mapping[str, object],
    units: str,
) -> list[dict[str, object]]:
    if not check_prog_temps(facts).ok or not caps.profile.prog_bounds:
        return []
    labels = (
        ("ice_temp", "ice profile"),
        ("eco_temp", "eco profile"),
        ("comf_temp", "comfort profile"),
    )
    controls: list[dict[str, object]] = []
    for key, label in labels:
        if key == "ice_temp" and not caps.profile.limits.ice_editable:
            continue
        bounds = caps.profile.prog_bounds.get(key)
        if bounds is None:
            continue
        low, high = _unit_bounds(bounds, units)
        value = _number(status.get(key))
        controls.append(
            _control(
                key,
                label,
                "number",
                "set_prog_temp",
                value if value is not None else low,
                key=key,
                group="schedule",
                min=low,
                max=high,
                step=1.0 if units == "F" else 0.5,
                unit="°",
            )
        )
    return controls


def build_controls(
    facts: NodeFacts,
    caps: Capabilities,
    *,
    units: str,
    prefs: NodePrefs | None = None,
) -> list[dict[str, object]]:
    """Return the controls this node's product actually supports."""
    status = facts.status or {}
    setup = facts.setup.raw or {}
    view = NodeView.from_facts(facts)
    prefs = prefs if prefs is not None else NodePrefs()
    controls: list[dict[str, object]] = []
    for record in (
        _mode_control(facts, status, setup),
        _control_mode_control(facts, setup, units),
        _priority_control(caps, setup),
        _duty_limit_control(caps),
        _away_offset_control(caps, setup, units),
        _max_limit_control(caps, setup, units),
        (
            _toggle(
                "window_mode",
                "window mode",
                "set_window_mode",
                setup.get("window_mode_enabled") is True,
            )
            if caps.settings.window_mode
            else None
        ),
        (
            _toggle(
                "true_radiant",
                "true radiant",
                "set_true_radiant",
                setup.get("true_radiant_enabled") is True,
            )
            if caps.settings.true_radiant
            else None
        ),
        _lock_mode_control(caps, status),
        _node_power_control(facts, view),
    ):
        if record is not None:
            controls.append(record)
    controls.extend(_easy_runback_controls(facts, status, setup))
    controls.extend(_storage_controls(facts, caps, status, setup))
    controls.extend(_boost_controls(facts, caps, view, status, units, prefs))
    controls.extend(_profile_temp_controls(facts, caps, status, units))
    return controls


def _normalise_prog(prog: object) -> dict[str, list[int]]:
    payload = prog
    if isinstance(payload, Mapping) and isinstance(payload.get("prog"), Mapping):
        payload = payload["prog"]
    if not isinstance(payload, Mapping):
        return {}
    days: dict[str, list[int]] = {}
    for key in _PROG_DAY_KEYS:
        slots = payload.get(key)
        if isinstance(slots, (list, tuple)):
            # Keep positions stable: an invalid slot reads as off instead of
            # shifting every later slot onto the wrong hour.
            days[key] = [
                slot if isinstance(slot, int) and not isinstance(slot, bool) else 0
                for slot in slots
            ]
    return days


def _normalise_thermostat(prog: object) -> dict[str, list[dict[str, object]]]:
    payload = prog
    if isinstance(payload, Mapping) and isinstance(payload.get("prog"), Mapping):
        payload = payload["prog"]
    if not isinstance(payload, Mapping):
        return {}
    days: dict[str, list[dict[str, object]]] = {}
    for key in _PROG_DAY_KEYS:
        segments = payload.get(key)
        if isinstance(segments, (list, tuple)):
            days[key] = [
                {"m": segment.get("m"), "t": segment.get("t")}
                for segment in segments
                if isinstance(segment, Mapping)
            ]
    return days


def _normalise_charging(setup: Mapping[str, object]) -> dict[str, object] | None:
    conf = setup.get("charging_conf")
    if not isinstance(conf, Mapping):
        return None
    active = conf.get("active_days")
    slots: dict[str, object] = {}
    for key in ("slot_1", "slot_2"):
        slot = conf.get(key)
        if isinstance(slot, Mapping):
            slots[key] = {"start": slot.get("start"), "end": slot.get("end")}
    return {
        "active_days": list(active) if isinstance(active, (list, tuple)) else None,
        "slot_1": slots.get("slot_1"),
        "slot_2": slots.get("slot_2"),
    }


def build_schedule(
    facts: NodeFacts,
    caps: Capabilities,
    state: NodeState | None,
) -> dict[str, object]:
    """Return the editable schedule shape for this node, if it has one."""
    setup = facts.setup.raw or {}
    prog = state.prog if state is not None else None
    kind = caps.profile.programme_kind
    if kind == "thresholds":
        return {
            "kind": "thermostat",
            "editable": True,
            "thermostat": _normalise_thermostat(prog),
        }
    if check_charging_schedule(facts).ok:
        return {
            "kind": "charging",
            "editable": True,
            "charging": _normalise_charging(setup),
        }
    week = _normalise_prog(prog)
    if kind in {"profiles", "htr_mod"}:
        resolution = NodeView.from_facts(facts).prog_resolution()
        slots = max(
            (len(day) for day in week.values()),
            default=48 if resolution == 1 else 24,
        )
        if slots == 48:
            # A half-hourly wire array is authoritative for the grid.
            resolution = 1
        return {
            "kind": "profiles",
            "editable": True,
            # The wire stores a profile index; the catalogue orders the names.
            "profiles": list(caps.profile.limits.profiles),
            "resolution": resolution,
            "slots": slots,
            "week": week,
        }
    return {"kind": "none", "editable": False}


__all__ = ["build_controls", "build_schedule", "capabilities_for", "merged_state"]
