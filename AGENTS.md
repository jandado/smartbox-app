# AGENTS.md — smartbox-app

A local, single-process web app that shows the live smartbox wire: literal WS
frames, REST exchanges, the device they map to and the timing between them. The
browser is the frontend; the Python process is the server. There is no sidecar
and no replay.

This file is the operating manual for anyone working in the repo.

## Hard rules

- **Git.** Never run history-mutating commands (`commit`, `push`, `tag`,
  `merge`, `rebase`, `reset`, …). Leave changes in the working tree; commit only
  on an explicit instruction. Read-only git commands are fine.
- **Credentials.** Never read or print a `.env` file. Messages are redacted
  before they enter the log: `smartbox_app.messages` owns that rule, and nothing
  may bypass it.
- **Redaction belongs at capture.** A message is scrubbed before it enters the
  ring buffer or an export, never at display time. An unmasked token that
  reaches memory can reach a crash dump.
- **Wire facts have one home: `hass-smartbox/docs/api-*.md`.** This repo
  consumes them; it does not restate them.
- **Shipped text is self-contained.** Code, tests and docs state the reason for
  a decision. They never point at agent instructions or local-only files.

## Gates

- `uv run pytest -q`
- `uv run ruff check src tests` · `uv run ruff format --check src tests`
- `cd frontend && npm run check && npm test && npm run build`
- The build output in `src/smartbox_app/static/` is generated; change
  `frontend/` and rebuild rather than editing built files.

## Layout and boundaries

- `src/smartbox_app/messages.py` is the message model, redaction and summary.
- `src/smartbox_app/live.py` owns login, one `SmartboxSession`, the raw WS frame
  observer and the REST exchange observer. It is the only module that drives
  the protocol and the engine.
- `src/smartbox_app/server.py` serves the static bundle, a small JSON API and
  `/ws`. `smartbox.protocol.parse_path` annotates each served frame's `origin`.
- `frontend/src/lib/store.svelte.ts` owns UI state and applies frames to the
  device tree. `wire.ts` labels the server's `origin`; formatting belongs to
  `format.ts`. Components stay presentational.
- The UI must stay honest: observe-only controls are marked, and nothing is
  labelled as a replay because replay is not a feature.

## Working state

`docs/status.md` is the short live-state file: current focus, decisions and the
next three steps. Keep it to a 60-second read and prune as items close.
