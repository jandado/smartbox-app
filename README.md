# smartbox-app

A local, live-only window on the Smartbox / Haverland / Elnur wire. Connect it
to your account and see the raw WebSocket frames and REST exchanges as they
happen, what the session made of each one, and the controls the library exposes
for every box and heater.

It is the second consumer of the [`smartbox`](https://pypi.org/project/smartbox/)
library, built to make vendor behaviour visible enough to report and fix.

![The live stream and frame inspector](docs/screenshots/stream.png)

![A heater panel with controls and recent traffic](docs/screenshots/node.png)

*Screenshots use demo device names and a test session.*

## What it does

- **Live stream.** Every incoming WebSocket frame and REST exchange is listed
  with time, channel, device and result, and the latest 2,000 are kept in
  memory.
- **Raw inspector.** Select a row to see the literal frame or request/response,
  then copy it with the same redaction used by the export.
- **Device panels.** Click a box or heater to see its state, readings,
  diagnostics and the controls that actually exist for that controller.
- **Nothing is replayed.** The app is live-only: no trace upload, speed control
  or state timeline. It is a window, not a recorder.

## Quick start: container

The container is the simplest way to try it: no Python, Node or build tools on
the host. Docker users can replace `podman` with `docker` in the run and
compose commands.

```bash
podman run -d --name smartbox-app \
  -p 127.0.0.1:8765:8765 \
  -v smartbox-app-data:/data \
  ghcr.io/jandado/smartbox-app:0.1.0-rc.2
```

Open **http://localhost:8765/** and sign in with the account you use in your
heater brand's app or web portal.

The `0.1.0-rc.2` image is the current pre-release; the final release uses
`0.1.0` and `latest`. The container runs tokenless on its host-loopback publish
and keeps the refresh token and account prefill in the `smartbox-app-data`
volume.

The included `compose.yaml` uses the same port and volume:

```bash
podman compose up -d --build
podman compose logs -f
```

`--build` is only needed until the image is published, or when building from
source.

### Build it yourself

```bash
git clone https://github.com/jandado/smartbox-app
cd smartbox-app
podman build --format docker -t smartbox-app:0.1.0-rc.2 .
# Docker: docker build -f Containerfile -t smartbox-app:0.1.0-rc.2 .
```

`--format docker` keeps the image healthcheck; Podman's OCI format drops it.
The container workflow sets `oci-mediatypes: false` for the same reason, so
the published image keeps its `HEALTHCHECK`.

## Quick start: source

Requires Python 3.14.2 or newer. The static UI is committed, so no frontend
build is needed just to run the app.

```bash
git clone https://github.com/jandado/smartbox-app
cd smartbox-app
uv sync
uv run smartbox-app serve
```

The command prints a URL and opens it. That URL carries a one-use bootstrap
token; the server exchanges it for a session cookie, and every later request
and write must present that cookie and a same-origin request. The cookie lasts
for the life of the per-launch token, so a browser restart does not strand the
session.

## First run

Choose the brand the account was created with, then the email and password.
The brand matters: the same password fails under another brand. The app
remembers the brand and email, never the password, and tries the saved session
in the background while the page loads.

Writes are off until you arm them with the `writes off` toggle. Until then
every control is disabled. Armed, each control sends a named action to
`POST /api/write`; the server maps it to a named `session.writes` method, so a
free-form path never crosses the API.

## Exposure and credentials

- **Local tool.** This is a single-user diagnostic window over your account
  session. It has no user accounts, access control or remote-access features of
  its own.
- **Treat the port as the boundary.** The container runs tokenless, so anything
  that can reach the port acts as you. Keep the publish on `127.0.0.1`; for
  access from another machine, use an SSH tunnel. The app speaks plain HTTP.
- **The password is never stored.** It is exchanged once for a grant; the
  library caches only the refresh token, owner-only. Revoke that session in the
  vendor app if the host is lost.
- **Writes are explicit.** The UI starts with writes off, and every write is a
  named action.
- **Redaction is best-effort.** Secrets are masked and identifiers hashed
  (`serial_id` above a length threshold, node `uid` always). The inspector,
  copy button and export share the same text, which lowers the chance of
  leaking account details. Review anything before sharing it publicly.

## What you can do

The left rail lists the home, boxes and nodes. A message concerning a device
briefly pokes its row; fields that change in the panels pulse too.

- **Box:** model, firmware, serial, away mode, box power limit (0 = unlimited,
  otherwise 1,000–60,000 W) and a `no limit` toggle.
- **Heater settings:** control mode, priority, duty limit, away offset, max
  limit, window mode, true radiant, easy, runback, anti-grippage, node power
  limit and lock.
- **Storage settings:** mode, UI mode and target charge.
- **Schedules:** profile, thermostat and charging editors, including
  Fahrenheit and htr_mod profile-aware bounds.
- **Boost:** temperature and duration for full-boost controllers; legacy
  controllers write the device fields.
- **Diagnostics:** PCB temperature, error code, duty, window/heating indicators
  and the other fields the controller exposes.
- **Stream tools:** channel/direction/kind filters, search, follow, themes and
  an inspector.

## Known limits

Thermostat and charging schedule editors have synthetic test coverage only:
the maintainer's live account has no thermostat or storage node. Check those
editors against the vendor app before relying on a saved schedule, and remember
that arming writes sends real commands to real heaters.

## Source flags

```
--port N         0 picks a free port (default 8765)
--host ADDR      bind address (default 127.0.0.1)
--url-host HOST  host printed in the bootstrap URL (container: localhost)
--url-port N     port printed in the bootstrap URL (default: the bound port)
--no-browser     do not open a browser
--no-auth        skip the token (loopback hosts only)
--log-level LVL  DEBUG, INFO, WARNING or ERROR (default: WARNING)
```

`--no-auth` on a non-loopback bind needs the explicit container-only
`--allow-non-loopback-no-auth`; the image sets both. Keep its published port on
the host loopback.

## Development

The frontend needs Node 22.12 or newer, and the checked-in bundle means you
only install it when changing the UI.

```bash
# terminal 1: the API on the Vite proxy target, without the token guard
uv run smartbox-app serve --no-auth --no-browser --port 8765

# terminal 2: the UI
cd frontend
npm ci
npm run dev          # Vite on 5173, proxying /api and /ws to 127.0.0.1:8765
npm run check
npm test             # Vitest over wire helpers, store and components
npm run build        # rebuilds src/smartbox_app/static (committed)
```

The token guard is host-bound, so the dev server runs with `--no-auth` on
loopback. Keep `--port 8765` unless you also change `frontend/vite.config.ts`.

Python:

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run pytest
```

`src/smartbox_app/` holds the server, live source and message model.
`docs/ARCHITECTURE.md` explains the live-only read path; `docs/status.md` tracks
open work.

## Log and redaction

Each row is one message:

- `ws` incoming: the literal text frame with capture-time redaction applied
  (secrets masked, long identifiers pseudonymised), including the vendor
  envelope.
- `rest`: method, path, request and response/error bodies for a client call.
- `write`: folded into the REST exchange that carried it.

The node and box panels read current state from the live session on demand and
refresh their derived controls and schedule after a frame lands; they do not
rebuild a state history from the stream. The in-memory log keeps the latest
2,000 events, while session totals keep counting past that window.

## Release

The container workflow publishes `ghcr.io/jandado/smartbox-app` on `v*` tags.
Use a PEP 440 tag with a `v` prefix so the image version matches the package:

```bash
git tag v0.1.0-rc.2
git push origin v0.1.0-rc.2
```

The workflow runs the full test, lint, type and frontend-build gate before it
builds the multi-arch image. `0.1.0-rc.2` publishes only the pre-release tag;
`latest` is reserved for the final `0.1.0`.

## License

MIT. See [LICENSE](LICENSE). The built UI embeds Inter and JetBrains Mono
(SIL OFL 1.1) and the Svelte runtime (MIT); the Python dependencies are
MIT/Apache-2.0/PSF-2.0/BSD. Full texts are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
