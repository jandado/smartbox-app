# smartbox-app architecture

The app is a live-only window on one smartbox account. The Python process owns
the session; the browser owns the rendering.

## Layout

```text
src/smartbox_app/
  live.py        login + one SmartboxSession + message log + write delegation
  writes.py      allow-listed write validation and session.writes dispatch
  limits.py      shared power-limit bounds
  controls.py    capability-driven control and schedule payloads
  messages.py    raw Frame, SessionInfo, redaction, summary
  server.py      HTTP API, token guard, one live message socket
  cli.py         argument parsing and the server lifetime
frontend/
  src/lib/       types, format helpers, stores
  src/components stream, inspector, node/box panels, control rows,
                 schedule editors, session drawer, login
```

## Read path

1. `serve` binds the HTTP server and starts a `LiveSource`; it tries the saved
   account in the background while the page loads. If there is no token, the
   browser shows the login card.
2. `LiveSource.login` builds the config and token cache, then calls
   `SmartboxSession.connect` with:
   - `on_raw_frame` — every literal WS text frame, before parsing;
   - `on_exchange` — every REST client call the session makes, with request,
     response/error and elapsed time.
3. The session owns discovery, the catalog, the engine and the transport.
   The app reads `session.catalog`, `session.world`, `session.facts` and
   `session.writes`; it does not import the engine, client or transport.
4. `on_raw_frame` keeps the literal text and extracts only `event`, `dev_id`
   and `path` for filtering. Malformed and unknown frames are kept as
   `malformed`/`unknown`; the engine’s parsed path is unchanged and drops them.
5. `on_exchange` records one `exchange` frame with the method, path, request,
   response/error and latency. This is the REST evidence; there is no
   request/reply correlation and no separate state record.
6. `/ws` streams the backlog and then live frames. `/api/state` asks the live
   session for its current diagnostics when a panel opens and after a frame
   lands (debounced); there is no state timeline.
7. `controls.build_controls` turns each node's `Capabilities` into the
   settings that product exposes; the browser renders those records and never
   decides which setting exists. It also emits the schedule shape (profiles,
   thermostat segments or charging slots) from the resolved programme kind.
8. Full-boost controllers take activation parameters per write, so
   `LiveSource` keeps the app-side boost/runback values and passes them to the
   library's activation planner. Legacy controllers write the device fields.

## Message model

`messages.Frame` is the only record:

- `seq`, `ts`, `direction`, `kind`, `channel`
- `dev_id`, `path` for grouping
- `raw` — the literal WS text, or a JSON envelope for a REST exchange
- `body` — parsed only when the UI needs it
- `action`, `meta`

REST exchanges use `channel="rest"`, `kind="exchange"`, direction `out`, and a
JSON envelope in `raw`. WS messages use the literal server text. Redaction runs
when a record is built and again when it is exported.

## UI

- The stream and inspector show raw messages; selecting one shows its text.
- Stream rows, node recent traffic and box recent traffic share the same
  channel/verb/event/result vocabulary. Both lists run oldest → newest, so a
  frame keeps its position when moving between the stream and a device.
- A heater page is split into Overview / Schedule / Details. Overview owns the
  live controls, key metrics and full-height recent traffic; Schedule owns the
  profile week grid, thermostat segments or storage charging slots; Details
  owns the writable setup settings, identity, limits and secondary
  diagnostics.
- Controls are rendered generically from the server's records: toggles,
  segmented/native selects and bounded steppers. Reads use the library's
  target temperature and setpoint bounds, so htr_mod and Fahrenheit devices
  show the value and range their controller actually accepts.
- Node and box panels read current state from `/api/state`. A frame refreshes
  that projection (200 ms debounce), so controls and schedules follow live
  changes instead of freezing at panel-open time.
- Writes are gated in the browser and sent as named actions; the server maps
  them to `session.writes`.
- The session drawer is a modal: the background is inert, focus is trapped and
  restored, and Escape closes it.
- The session drawer shows one current live state, not a replay timeline.

## Auth and records

`serve` generates a session token and a separate one-use bootstrap token. The
printed URL carries the bootstrap token; `GET /?t=...` exchanges it for the
HttpOnly, SameSite=Strict session cookie, and the bootstrap token then stops
working. Every later request presents the cookie. Mutating requests also require
a same-origin `Origin`, and the `Host` header must name a loopback host, the
bound address or `--url-host`. `--no-auth` is limited to loopback hosts; the
container entrypoint opts into the non-loopback bind with
`--allow-non-loopback-no-auth` and still relies on a host-loopback publish.

The session record (and therefore the export) carries the hashed account
digest, never the raw brand/email. `/api/account` exists only to prefill the
login card and is not part of the recorded log.

REST exchanges are classified as writes from the client method name
(`set_*`/`post`), because the exchange observer reports the method, not the HTTP
verb. Session totals are kept outside the capped 2,000-event display log.

## Deliberate limits

- No replay, trace upload, source switching, speed or snapshot timeline.
- No request/reply correlation; a write and its confirmation are separate
  messages.
- No raw HTTP text: REST evidence is the method/path/body/response envelope.
- No Home Assistant concepts in the library or the app.
