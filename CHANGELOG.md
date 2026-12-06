# Changelog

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
