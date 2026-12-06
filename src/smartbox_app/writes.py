"""Allow-listed write validation and domain dispatch for the diagnostics app.

Every write from the browser names a fixed action; this module validates JSON
inputs against the node's merged facts/capabilities and delegates wire routing
to ``session.writes``.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from smartbox.device import (
    BOOST_TIME_MIN,
    RUNBACK_TIME_DEFAULT,
    RUNBACK_TIME_STEP,
    BoostPlanError,
    BoostPreferences,
    Capabilities,
    NodeFacts,
    NodeView,
    StorageIntent,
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
    htr_mod_setpoint_limits,
    is_thermostat_surface,
    plan_boost,
    plan_runback,
    runback_max_minutes,
)
from smartbox.device.capabilities import check_target_charge, check_thermostat_prog
from smartbox.protocol import (
    VALID_PRIORITIES,
    celsius_to_node_units,
    node_units_to_celsius,
)
from smartbox.session import SmartboxSession

from .controls import NodePrefs, away_offset_bounds, capabilities_for
from .limits import POWER_LIMIT_MAX, POWER_LIMIT_MIN, POWER_LIMIT_UNLIMITED

#: Operations that act on the box rather than one node.
DEVICE_ACTIONS = frozenset({"set_away", "set_power_limit"})
_PROG_DAY_KEYS = ("0", "1", "2", "3", "4", "5", "6")


class WriteError(Exception):
    """A write was refused before or by the vendor."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class NodeWriteContext:
    """Resolved node facts, merged view, prefs, and unit for one write action."""

    session: SmartboxSession
    dev_id: str
    key: str
    facts: NodeFacts
    view: NodeView
    units: str
    prefs: NodePrefs


_NodeWriteHandler = Callable[[NodeWriteContext, object], Awaitable[None]]


def _float(value: object, label: str) -> float:
    """Parse a JSON number or numeric string, refusing bool and junk."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise WriteError(f"{label} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise WriteError(f"{label} must be a number") from err
    if not math.isfinite(number):
        raise WriteError(f"{label} must be a finite number")
    return number


def _integer(value: object, label: str) -> int:
    """Parse a whole number, refusing bool, fractions and junk."""
    if isinstance(value, bool):
        raise WriteError(f"{label} must be a whole number")
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as err:
        raise WriteError(f"{label} must be a whole number") from err
    if not math.isfinite(number) or not number.is_integer():
        raise WriteError(f"{label} must be a whole number")
    return int(number)


def _mapping(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise WriteError(f"{label} must be an object")
    return value


def number_or_none(value: object) -> float | None:
    """Coerce a wire number to float, returning None for bool, None, or junk."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None


def node_units(facts: NodeFacts) -> str:
    """Return the node's display unit from the merged projection."""
    return (NodeView.from_facts(facts).units() or "C").upper()


def setpoint_bounds(
    facts: NodeFacts | None, caps: Capabilities | None
) -> list[float] | None:
    """Return the setpoint range the UI may nudge within."""
    if facts is None or caps is None:
        return None
    if not caps.profile.temperature_surface:
        return None
    units = node_units(facts)
    status = dict(facts.status)
    status.setdefault("units", units)
    if facts.is_htr_mod and facts.htr_mod_policy is not None:
        limits = htr_mod_setpoint_limits(status, facts.htr_mod_policy)
        if limits is not None:
            return [limits[0], limits[1]]
    low, high = caps.profile.climate_bounds
    if units == "F":
        return [celsius_to_node_units(low, "F"), celsius_to_node_units(high, "F")]
    return [low, high]


def _boost_preferences(prefs: NodePrefs) -> BoostPreferences:
    """Translate the app's node prefs into the library's activation input."""
    return BoostPreferences(
        boost_temp_c=prefs.boost_temp_c,
        boost_time=prefs.boost_time,
        runback_temp_c=prefs.runback_temp_c,
        runback_time=prefs.runback_time,
    )


def _schedule_days(value: object, profile_count: int) -> dict[str, list[int]]:
    payload = _mapping(value, "schedule")
    unknown = set(payload) - set(_PROG_DAY_KEYS)
    if unknown:
        raise WriteError(f"unknown schedule days: {sorted(unknown)}")
    days: dict[str, list[int]] = {}
    for day, slots in payload.items():
        if (
            not isinstance(slots, (list, tuple))
            or len(slots) not in (24, 48)
            or not all(
                isinstance(slot, int)
                and not isinstance(slot, bool)
                and 0 <= slot < profile_count
                for slot in slots
            )
        ):
            raise WriteError(
                f"schedule day {day} must have 24 or 48 profile slots "
                f"in 0..{profile_count - 1}"
            )
        days[str(day)] = list(slots)
    if not days:
        raise WriteError("schedule must name at least one day")
    return days


def _thermostat_days(value: object) -> dict[str, list[dict[str, object]]]:
    payload = _mapping(value, "thermostat schedule")
    unknown = set(payload) - set(_PROG_DAY_KEYS)
    if unknown:
        raise WriteError(f"unknown thermostat days: {sorted(unknown)}")
    missing = set(_PROG_DAY_KEYS) - set(payload)
    if missing:
        raise WriteError("thermostat schedule must carry all seven days")
    days: dict[str, list[dict[str, object]]] = {}
    for day, segments in payload.items():
        if not isinstance(segments, (list, tuple)):
            raise WriteError(f"thermostat day {day} must be a list")
        rows: list[dict[str, object]] = []
        for segment in segments:
            row = _mapping(segment, "thermostat segment")
            minute = _integer(row.get("m"), "segment end minute")
            if not 0 <= minute <= 1440:
                raise WriteError("segment end minute must be 0..1440")
            rows.append({"m": minute, "t": _float(row.get("t"), "segment temperature")})
        days[str(day)] = rows
    return days


def _active_days(value: object) -> list[int] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 7:
        raise WriteError("charging days must be seven booleans")
    return [1 if item else 0 for item in value]


def _charging_slot(value: object, label: str) -> dict[str, int] | None:
    if value is None:
        return None
    payload = _mapping(value, label)
    start = _integer(payload.get("start"), f"{label} start")
    end = _integer(payload.get("end"), f"{label} end")
    if not 0 <= start <= 1440 or not 0 <= end <= 1440:
        raise WriteError(f"{label} bounds must be 0..1440 minutes")
    return {"start": start, "end": end}


async def write_device(
    session: SmartboxSession, dev_id: str, action: str, value: object
) -> None:
    """Validate and dispatch a box-level write action."""
    writes = session.writes
    if action == "set_away":
        await writes.set_away(dev_id, bool(value))
        return
    limit = _integer(value, "power limit")
    if limit != POWER_LIMIT_UNLIMITED and not (
        POWER_LIMIT_MIN <= limit <= POWER_LIMIT_MAX
    ):
        raise WriteError(
            f"power limit must be 0 (no limit) or {POWER_LIMIT_MIN}.."
            f"{POWER_LIMIT_MAX} W"
        )
    await writes.set_power_limit(dev_id, limit)


async def write_node(
    session: SmartboxSession,
    dev_id: str,
    key: str,
    action: str,
    value: object,
    *,
    facts: NodeFacts,
    prefs: NodePrefs,
) -> None:
    """Validate and dispatch a node-level write action."""
    node_type, _, addr = key.partition("/")
    if not node_type or not addr:
        raise WriteError("malformed node key")
    if session.node(dev_id, key) is None:
        raise WriteError("unknown node", status=404)
    session_view = getattr(session, "view", None)
    view = (
        session_view(dev_id, key)
        if callable(session_view)
        else NodeView.from_facts(facts)
    )
    ctx = NodeWriteContext(
        session=session,
        dev_id=dev_id,
        key=key,
        facts=facts,
        view=view,
        units=node_units(facts),
        prefs=prefs,
    )
    handler = _NODE_WRITE_HANDLERS.get(action)
    if handler is None:
        raise WriteError(f"unsupported action {action!r}")
    await handler(ctx, value)


async def _write_setpoint(ctx: NodeWriteContext, value: object) -> None:
    setpoint = _float(value, "setpoint")
    caps = capabilities_for(ctx.facts)
    if not caps.profile.temperature_surface:
        raise WriteError("this node has no temperature surface")
    bounds = setpoint_bounds(ctx.facts, caps)
    if bounds is not None and not bounds[0] <= setpoint <= bounds[1]:
        raise WriteError(
            f"setpoint must be between {bounds[0]:g} and {bounds[1]:g} °{ctx.units}"
        )
    await ctx.session.writes.set_setpoint(ctx.dev_id, ctx.key, setpoint)


async def _write_mode(ctx: NodeWriteContext, value: object) -> None:
    if not capabilities_for(ctx.facts).profile.temperature_surface:
        raise WriteError("this node has no temperature surface")
    await ctx.session.writes.set_mode(ctx.dev_id, ctx.key, str(value))


async def _write_lock(ctx: NodeWriteContext, value: object) -> None:
    await ctx.session.writes.set_lock(ctx.dev_id, ctx.key, bool(value))


async def _write_boost(ctx: NodeWriteContext, value: object) -> None:
    writes = ctx.session.writes
    options = controller_for(ctx.facts).boost_options(ctx.facts, ctx.facts.status)
    if not bool(value):
        await writes.set_boost(ctx.dev_id, ctx.key, on=False, legacy=options.legacy)
        return
    selected = ctx.prefs.boost_mode
    if (
        selected is None
        or not check_boost_mode(ctx.facts, selected).ok
        or (selected == "runback" and not options.runback_params)
    ):
        selected = options.activation_mode if options.path == "mode" else None
    try:
        if selected == "runback":
            runback_plan = plan_runback(ctx.facts, _boost_preferences(ctx.prefs))
            await writes.apply_boost_plan(ctx.dev_id, ctx.key, runback_plan)
            return
        if selected in ("advanced_slot", "max_temp_fixed_time"):
            await writes.set_boost_mode(ctx.dev_id, ctx.key, active=True, mode=selected)
            return
        boost_plan = plan_boost(ctx.facts, _boost_preferences(ctx.prefs))
        if selected == "temp_and_time":
            await writes.set_boost_mode(
                ctx.dev_id,
                ctx.key,
                active=True,
                mode="temp_and_time",
                temperature=boost_plan.temperature,
                time_minutes=boost_plan.minutes,
            )
            return
    except BoostPlanError as err:
        raise WriteError(f"boost refused: {err.reason}") from err
    await writes.apply_boost_plan(ctx.dev_id, ctx.key, boost_plan)


async def _write_window_mode(ctx: NodeWriteContext, value: object) -> None:
    if not capabilities_for(ctx.facts).settings.window_mode:
        raise WriteError("window mode is not available on this node")
    await ctx.session.writes.set_window_mode(ctx.dev_id, ctx.key, bool(value))


async def _write_true_radiant(ctx: NodeWriteContext, value: object) -> None:
    if not capabilities_for(ctx.facts).settings.true_radiant:
        raise WriteError("true radiant is not available on this node")
    await ctx.session.writes.set_true_radiant(ctx.dev_id, ctx.key, bool(value))


async def _write_away_offset(ctx: NodeWriteContext, value: object) -> None:
    if not capabilities_for(ctx.facts).settings.away_offset:
        raise WriteError("away offset is not available on this node")
    offset = _float(value, "away offset")
    low, high, _step = away_offset_bounds(ctx.units)
    if not low <= offset <= high:
        raise WriteError(
            f"away offset must be between {low:g} and {high:g} °{ctx.units}"
        )
    await ctx.session.writes.set_away_offset(ctx.dev_id, ctx.key, offset)


async def _write_priority(ctx: NodeWriteContext, value: object) -> None:
    if not capabilities_for(ctx.facts).settings.priority:
        raise WriteError("priority is not available on this node")
    priority = str(value)
    if priority not in VALID_PRIORITIES:
        raise WriteError("priority must be low, medium or high")
    await ctx.session.writes.set_priority(ctx.dev_id, ctx.key, priority)


async def _write_max_stemp_limit(ctx: NodeWriteContext, value: object) -> None:
    caps = capabilities_for(ctx.facts)
    if not caps.settings.max_temp_limit:
        raise WriteError("the max limit is not available on this node")
    limit = _float(value, "max limit")
    if limit < 0:
        raise WriteError("max limit must be >= 0")
    limit_c = None if limit <= 0 else node_units_to_celsius(limit, ctx.units)
    low, high = caps.profile.max_limit_bounds
    if limit_c is not None and not low <= limit_c <= high:
        raise WriteError(
            "max limit must be between "
            f"{celsius_to_node_units(low, ctx.units):g} and "
            f"{celsius_to_node_units(high, ctx.units):g} °{ctx.units}"
        )
    await ctx.session.writes.set_max_stemp_limit(
        ctx.dev_id, ctx.key, None if limit <= 0 else limit
    )


async def _write_control_mode(ctx: NodeWriteContext, value: object) -> None:
    choices = control_mode_choices(
        ctx.facts.pid, ctx.facts.node_type, ctx.facts.setup, ctx.units
    )
    index = _integer(value, "control mode")
    if not check_control_mode(ctx.facts).ok or not choices:
        raise WriteError("control mode is not available on this node")
    if index not in {choice for _label, choice in choices}:
        raise WriteError("control mode is not one of the offered modes")
    await ctx.session.writes.set_control_mode(ctx.dev_id, ctx.key, index)


async def _write_duty_limit(ctx: NodeWriteContext, value: object) -> None:
    caps = capabilities_for(ctx.facts)
    value_int = _integer(value, "duty limit")
    offered = {choice for _label, choice in caps.settings.duty_limit_options}
    if not caps.settings.duty_limit or value_int not in offered:
        raise WriteError("duty limit is not one of the offered values")
    await ctx.session.writes.set_extra_options(
        ctx.dev_id, ctx.key, {"user_duty_limit": value_int}
    )


async def _write_easy(ctx: NodeWriteContext, value: object) -> None:
    if not check_easy(ctx.facts).ok:
        raise WriteError("easy is not available on this node")
    await ctx.session.writes.set_easy(ctx.dev_id, ctx.key, bool(value))


async def _write_runback(ctx: NodeWriteContext, value: object) -> None:
    if not check_runback(ctx.facts).ok:
        raise WriteError("runback is not available on this node")
    await ctx.session.writes.set_runback(ctx.dev_id, ctx.key, bool(value))


async def _write_anti_grippage(ctx: NodeWriteContext, value: object) -> None:
    if (
        not is_thermostat_surface(ctx.facts.node_type, ctx.facts.pid)
        or "anti_grippage" not in ctx.facts.setup
    ):
        raise WriteError("anti-grippage is not available on this node")
    await ctx.session.writes.set_setup_value(
        ctx.dev_id, ctx.key, "anti_grippage", "on" if bool(value) else "off"
    )


async def _write_node_power_limit(ctx: NodeWriteContext, value: object) -> None:
    if not check_node_power_limit(ctx.facts).ok:
        raise WriteError("the node power limit is not available here")
    limit = _integer(value, "node power limit")
    if not 0 <= limit <= POWER_LIMIT_MAX:
        raise WriteError(f"node power limit must be between 0 and {POWER_LIMIT_MAX} W")
    await ctx.session.writes.set_node_power_limit(ctx.dev_id, ctx.key, limit)


async def _write_storage_ui_mode(ctx: NodeWriteContext, value: object) -> None:
    if not check_storage_ui_mode(ctx.facts).ok:
        raise WriteError("storage UI mode is not available on this node")
    caps = controller_for(ctx.facts).capabilities(ctx.facts)
    ui_mode = _integer(value, "storage UI mode")
    if ui_mode not in {index for _label, index in caps.storage.ui_modes}:
        raise WriteError("storage UI mode is not one of the offered values")
    await ctx.session.writes.set_storage_ui_mode(ctx.dev_id, ctx.key, ui_mode)


async def _write_target_charge(ctx: NodeWriteContext, value: object) -> None:
    charge = _integer(value, "target charge")
    if not check_target_charge(ctx.facts, charge).ok:
        raise WriteError("target charge must be 0 or 100 on this node")
    await ctx.session.writes.set_target_charge(ctx.dev_id, ctx.key, charge)


async def _write_storage_intent(ctx: NodeWriteContext, value: object) -> None:
    try:
        intent = StorageIntent(str(value))
    except ValueError as err:
        raise WriteError("unknown storage mode") from err
    try:
        await ctx.session.writes.set_storage_intent(ctx.dev_id, ctx.key, intent)
    except ValueError as err:
        raise WriteError("storage mode is not offered on this node") from err


async def _write_lock_mode(ctx: NodeWriteContext, value: object) -> None:
    shape = controller_for(ctx.facts).capabilities(ctx.facts).lock
    if shape.kind != "int":
        raise WriteError("lock mode is not available on this node")
    state_value = _integer(value, "lock mode")
    if state_value not in (0, 1, 2):
        raise WriteError("lock mode must be 0, 1 or 2")
    await ctx.session.writes.set_lock(ctx.dev_id, ctx.key, state_value)


async def _write_boost_temp(ctx: NodeWriteContext, value: object) -> None:
    caps = capabilities_for(ctx.facts)
    options = controller_for(ctx.facts).boost_options(ctx.facts, ctx.facts.status)
    if not caps.boost.available or not options.params:
        raise WriteError("boost temperature is not editable on this node")
    temperature = _float(value, "boost temperature")
    low_c, high_c = caps.profile.boost_bounds
    low = celsius_to_node_units(low_c, ctx.units)
    high = celsius_to_node_units(high_c, ctx.units)
    if not low <= temperature <= high:
        raise WriteError(
            f"boost temperature must be between {low:g} and {high:g} °{ctx.units}"
        )
    if options.params_editable:
        encoded = ctx.view.extra_temp_from_node_units(temperature)
        await ctx.session.writes.set_extra_options(
            ctx.dev_id, ctx.key, {"boost_temp": f"{encoded:.1f}"}
        )
    else:
        ctx.prefs.boost_temp_c = node_units_to_celsius(temperature, ctx.units)


async def _write_boost_time(ctx: NodeWriteContext, value: object) -> None:
    caps = capabilities_for(ctx.facts)
    options = controller_for(ctx.facts).boost_options(ctx.facts, ctx.facts.status)
    if not caps.boost.available or not options.params:
        raise WriteError("boost duration is not editable on this node")
    minutes = _integer(value, "boost duration")
    if not BOOST_TIME_MIN <= minutes <= caps.profile.limits.boost_max_minutes:
        raise WriteError(
            "boost duration must be between "
            f"{BOOST_TIME_MIN} and "
            f"{caps.profile.limits.boost_max_minutes} minutes"
        )
    if options.params_editable:
        await ctx.session.writes.set_extra_options(
            ctx.dev_id, ctx.key, {"boost_time": minutes}
        )
    else:
        ctx.prefs.boost_time = minutes


async def _write_boost_mode_pref(ctx: NodeWriteContext, value: object) -> None:
    options = controller_for(ctx.facts).boost_options(ctx.facts, ctx.facts.status)
    mode = str(value)
    if not check_boost_mode(ctx.facts, mode).ok or (
        mode == "runback" and not options.runback_params
    ):
        raise WriteError("the boost mode is not offered on this node")
    ctx.prefs.boost_mode = mode


async def _write_runback_temp(ctx: NodeWriteContext, value: object) -> None:
    caps = capabilities_for(ctx.facts)
    if (
        not controller_for(ctx.facts)
        .boost_options(ctx.facts, ctx.facts.status)
        .runback_params
    ):
        raise WriteError("runback is not offered on this node")
    temperature = _float(value, "runback temperature")
    runback_low, runback_high = ctx.view.runback_limits()
    if runback_low is None or runback_high is None:
        runback_low = celsius_to_node_units(caps.profile.limits.min_c, ctx.units)
        runback_high = celsius_to_node_units(caps.profile.limits.max_c, ctx.units)
    if not runback_low <= temperature <= runback_high:
        raise WriteError(
            "runback temperature must be between "
            f"{runback_low:g} and {runback_high:g} °{ctx.units}"
        )
    ctx.prefs.runback_temp_c = node_units_to_celsius(temperature, ctx.units)


async def _write_runback_time(ctx: NodeWriteContext, value: object) -> None:
    if (
        not controller_for(ctx.facts)
        .boost_options(ctx.facts, ctx.facts.status)
        .runback_params
    ):
        raise WriteError("runback is not offered on this node")
    minutes = _integer(value, "runback duration")
    maximum = runback_max_minutes(ctx.facts)
    if not RUNBACK_TIME_DEFAULT <= minutes <= maximum:
        raise WriteError(
            f"runback duration must be between {RUNBACK_TIME_DEFAULT} and "
            f"{maximum} minutes"
        )
    if minutes % RUNBACK_TIME_STEP:
        raise WriteError(f"runback duration must use {RUNBACK_TIME_STEP}-minute steps")
    ctx.prefs.runback_time = minutes


async def _write_prog_temp(ctx: NodeWriteContext, value: object) -> None:
    if not check_prog_temps(ctx.facts).ok:
        raise WriteError("profile temperatures are not writable here")
    data = _mapping(value, "profile temperature")
    profile_key = str(data.get("key"))
    if profile_key not in ("ice_temp", "eco_temp", "comf_temp"):
        raise WriteError("unknown profile temperature")
    current = {
        key_name: number_or_none(ctx.facts.status.get(key_name))
        for key_name in ("ice_temp", "eco_temp", "comf_temp")
    }
    current[profile_key] = _float(data.get("value"), profile_key)
    await ctx.session.writes.set_prog_temps(
        ctx.dev_id,
        ctx.key,
        ice_temp=current["ice_temp"],
        eco_temp=current["eco_temp"],
        comf_temp=current["comf_temp"],
        changed=profile_key,
    )


async def _write_schedule(ctx: NodeWriteContext, value: object) -> None:
    caps = capabilities_for(ctx.facts)
    if caps.profile.programme_kind not in {"profiles", "htr_mod"}:
        raise WriteError("this node has no profile schedule")
    days = _schedule_days(value, len(caps.profile.limits.profiles))
    await ctx.session.writes.set_prog(ctx.dev_id, ctx.key, days)


async def _write_schedule_resolution(ctx: NodeWriteContext, value: object) -> None:
    resolution = _integer(value, "schedule resolution")
    if resolution not in (0, 1):
        raise WriteError("schedule resolution must be 0 or 1")
    if ctx.view.prog_resolution() is None:
        raise WriteError("this node does not advertise a schedule resolution")
    await ctx.session.writes.set_prog_resolution(ctx.dev_id, ctx.key, resolution)


async def _write_thermostat_schedule(ctx: NodeWriteContext, value: object) -> None:
    if not check_thermostat_prog(ctx.facts).ok:
        raise WriteError("this node has no thermostat schedule")
    await ctx.session.writes.set_thermostat_prog(
        ctx.dev_id, ctx.key, _thermostat_days(value)
    )


async def _write_charging_schedule(ctx: NodeWriteContext, value: object) -> None:
    if not check_charging_schedule(ctx.facts).ok:
        raise WriteError("this node has no charging schedule")
    data = _mapping(value, "charging schedule")
    await ctx.session.writes.set_charging_conf(
        ctx.dev_id,
        ctx.key,
        active_days=_active_days(data.get("active_days")),
        slot_1=_charging_slot(data.get("slot_1"), "slot 1"),
        slot_2=_charging_slot(data.get("slot_2"), "slot 2"),
    )


#: Node-level write dispatch table; the allow-list derives from this map.
_NODE_WRITE_HANDLERS: dict[str, _NodeWriteHandler] = {
    "set_setpoint": _write_setpoint,
    "set_mode": _write_mode,
    "set_lock": _write_lock,
    "set_boost": _write_boost,
    "set_window_mode": _write_window_mode,
    "set_true_radiant": _write_true_radiant,
    "set_away_offset": _write_away_offset,
    "set_priority": _write_priority,
    "set_max_stemp_limit": _write_max_stemp_limit,
    "set_control_mode": _write_control_mode,
    "set_duty_limit": _write_duty_limit,
    "set_easy": _write_easy,
    "set_runback": _write_runback,
    "set_anti_grippage": _write_anti_grippage,
    "set_node_power_limit": _write_node_power_limit,
    "set_storage_ui_mode": _write_storage_ui_mode,
    "set_target_charge": _write_target_charge,
    "set_storage_intent": _write_storage_intent,
    "set_lock_mode": _write_lock_mode,
    "set_boost_temp": _write_boost_temp,
    "set_boost_time": _write_boost_time,
    "set_boost_mode_pref": _write_boost_mode_pref,
    "set_runback_temp": _write_runback_temp,
    "set_runback_time": _write_runback_time,
    "set_prog_temp": _write_prog_temp,
    "set_schedule": _write_schedule,
    "set_schedule_resolution": _write_schedule_resolution,
    "set_thermostat_schedule": _write_thermostat_schedule,
    "set_charging_schedule": _write_charging_schedule,
}

#: The only operations a browser may ask for. A free-form path never crosses
#: the API: the UI names an action, the server maps it to a named write method.
WRITE_ACTIONS: frozenset[str] = DEVICE_ACTIONS | frozenset(_NODE_WRITE_HANDLERS)

__all__ = [
    "DEVICE_ACTIONS",
    "WRITE_ACTIONS",
    "NodeWriteContext",
    "WriteError",
    "node_units",
    "number_or_none",
    "setpoint_bounds",
    "write_device",
    "write_node",
]
