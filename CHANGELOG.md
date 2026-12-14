# Changelog

## 0.1.0 — 2026-12-14

First stable release.

- Pin `smartbox 3.3.0`, the final library release paired with the app.
- Keep node health in sync with the live status, so the overview health dot
  follows connection changes without a manual refresh.
- Replay the captured backlog as one bulk WebSocket message. Replayed frames
  skip the rail pokes and per-frame state refreshes, so a new browser session
  catches up quickly.
- Build the container image with Docker media types so the image-level
  `HEALTHCHECK` is retained.

Requires Python 3.14.2+ and `smartbox` 3.3.0.

## 0.1.0rc2 — 2026-12-08

- Pin `smartbox 3.3.0rc4`. Helki heaters on firmware 1.7+ now carry the integer
  child-lock payload, and the quick lock toggle works on those nodes.
- Keep the live `away`, power-limit and node setpoint from `/api/state`; the
  login snapshot no longer overwrites them after a write.
- Report `sending` / `confirming` / `settled` in the shared tab bar, so the
  write state stays visible on Overview, Schedule and Details.
- Show a compact failed-request result (`404 · N ms`) and keep the full error
  in the tooltip; label the stored heater mode as base mode.

Requires Python 3.14.2+ and `smartbox` 3.3.0rc4.

## 0.1.0rc1 — 2026-12-08

First public pre-release.

- Live-only view of the `smartbox` WebSocket and REST traffic, with a raw
  frame/request inspector, device panels and a bounded in-memory log.
- Tokenless container mode on a host-loopback publish, plus the source install
  with a per-launch bootstrap token.
- Capture-time redaction of secrets and identifiers; the inspector, copy button
  and export share the same text.
- Capability-driven controls and schedule editors for heater, storage,
  thermostat and power families.
- Writes are armed explicitly and every write is a named action.

Known limits: thermostat and charging schedule editors are synthetic-only
because the maintainer's account has no such hardware. Requires Python 3.14.2+
and `smartbox` 3.3.0rc3.
