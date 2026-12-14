# smartbox-app status

*Updated 2026-12-14. Keep this short and prune as items close.*

## Current

- `0.1.0` is the first stable release; the `v0.1.0` container tag publishes
  `0.1.0`, `0.1` and `latest` to GHCR.
- Live-only. Replay, trace upload, source switching and the state timeline are
  removed.
- The library exposes an optional raw WS frame observer and a REST exchange
  observer through `SmartboxSession.connect`; capture redaction and observer
  wiring are covered by tests.
- The app records literal WS text plus a small `event`/`dev_id`/`path` locator;
  malformed and unknown frames are visible.
- REST requests and responses are recorded as one exchange record; there is no
  correlation.
- Node and box panels read current session state on demand, with a periodic
  session/state refresh and a rail that survives buffer eviction.
- Controls and schedules are capability-driven on the server: heater,
  storage, thermostat and power families expose only what their product
  supports, including boost/runback parameters and the htr_mod status policy.
- CI runs pytest, ruff, mypy, svelte-check, Vitest and the bundle-reproduction
  check before the container job. The Host header is allowlisted, subscriber
  queues are bounded, and the container installs the hashed lock file.

## Open

- Thermostat and charging schedule editors have synthetic coverage only; the
  live account has no thermostat or storage node.
- The desktop layout keeps a 1000 px minimum width; a stacked layout for
  narrow viewports and high zoom is not implemented.
