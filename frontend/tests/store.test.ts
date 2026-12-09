import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

import {
  bootstrap,
  connect,
  ingest,
  logout,
  nodeOf,
  refreshSession,
  refreshState,
  reset,
  scheduleDrafts,
  selectBox,
  selectNode,
  showStream,
  ui,
  visibleFrames,
  writeNode,
} from '../src/lib/store.svelte';
import type { RawFrame } from '../src/lib/types';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function snapshotFrame(seq = 1): RawFrame {
  return {
    type: 'frame',
    seq,
    ts: '2026-12-07T00:00:00.000Z',
    dir: 'in',
    kind: 'snapshot',
    channel: 'ws',
    body: [
      {
        name: 'Home',
        devs: [
          {
            dev_id: 'd1',
            name: 'Hall Box',
            devData: {
              connected: true,
              away_status: { away: false },
              htr_system: { power_limit: 4000 },
              nodes: [
                {
                  type: 'htr',
                  addr: 0,
                  name: 'Living',
                  installed: true,
                  status: { mode: 'manual', stemp: '21.0', units: 'C' },
                  setup: { units: 'C' },
                },
                {
                  type: 'htr',
                  addr: 1,
                  name: 'Study',
                  installed: true,
                  status: { mode: 'auto', stemp: '19.5', units: 'C' },
                  setup: { units: 'C' },
                },
              ],
            },
          },
        ],
      },
    ],
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => jsonResponse({ type: 'state', payload: { devices: [] } })),
  );
  reset();
  ui.filters = { dir: 'all', q: '', kind: 'all' };
  ui.authenticated = true;
  ui.booting = false;
  ui.lastAccount = null;
  ui.writeError = '';
  ui.writeBusy = '';
  ui.loginError = '';
});

afterEach(() => {
  reset();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('store frame ingestion and filtering', () => {
  test('read and write filters match client method names, not HTTP verbs', () => {
    ingest({
      type: 'frame',
      seq: 1,
      ts: '2026-12-07T00:00:01.000Z',
      dir: 'out',
      kind: 'exchange',
      channel: 'rest',
      body: { method: 'get_nodes', path: 'devs/d1/mgr/nodes', ms: 4 },
    });
    ingest({
      type: 'frame',
      seq: 2,
      ts: '2026-12-07T00:00:02.000Z',
      dir: 'out',
      kind: 'exchange',
      channel: 'rest',
      body: { method: 'set_power_limit', path: 'devs/d1/htr_system/power_limit', ms: 8 },
    });
    ingest({
      type: 'frame',
      seq: 3,
      ts: '2026-12-07T00:00:03.000Z',
      dir: 'out',
      kind: 'exchange',
      channel: 'rest',
      body: { method: 'post', path: 'devs/d1/htr/0/status', ms: 6 },
    });

    ui.filters.dir = 'read';
    expect(visibleFrames().map((f) => f.seq)).toEqual([1]);

    ui.filters.dir = 'write';
    expect(visibleFrames().map((f) => f.seq)).toEqual([2, 3]);
  });

  test('live frames poke their node or box; snapshots and replays do not', () => {
    ingest(snapshotFrame(1));
    expect(ui.pokes).toEqual({});

    ingest({
      type: 'frame',
      seq: 2,
      ts: '2026-12-07T00:00:02.000Z',
      dir: 'in',
      kind: 'update',
      channel: 'ws',
      dev_id: 'd1',
      path: '/htr/0/status',
      origin: { dev_id: 'd1', node_type: 'htr', addr: '0', slot: 'status', managed: null },
      body: { stemp: '22.0' },
    });
    expect(ui.pokes['d1|htr/0']).toBe(1);

    ingest({
      type: 'frame',
      seq: 3,
      ts: '2026-12-07T00:00:03.000Z',
      dir: 'in',
      kind: 'update',
      channel: 'ws',
      dev_id: 'd1',
      path: '/mgr/away_status',
      origin: { dev_id: 'd1', node_type: null, addr: null, slot: null, managed: 'mgr/away_status' },
      body: { away: false },
    });
    expect(ui.pokes['d1|']).toBe(1);

    ingest({
      type: 'frame',
      seq: 4,
      ts: '2026-12-07T00:00:04.000Z',
      dir: 'out',
      kind: 'exchange',
      channel: 'rest',
      dev_id: 'd1',
      path: 'devs/d1/htr/0/version',
      origin: { dev_id: 'd1', node_type: 'htr', addr: '0', slot: 'version', managed: null },
      body: { method: 'get_node_version', path: 'devs/d1/htr/0/version', ms: 2 },
    });
    expect(ui.pokes['d1|htr/0']).toBe(2);

    // A replay of an older frame and a new snapshot must not poke.
    ingest({
      type: 'frame',
      seq: 2,
      ts: '2026-12-07T00:00:02.000Z',
      dir: 'in',
      kind: 'update',
      channel: 'ws',
      dev_id: 'd1',
      path: '/htr/0/status',
      origin: { dev_id: 'd1', node_type: 'htr', addr: '0', slot: 'status', managed: null },
      body: { stemp: '22.0' },
    });
    ingest(snapshotFrame(5));
    ingest(
      {
        type: 'frame',
        seq: 6,
        ts: '2026-12-07T00:00:06.000Z',
        dir: 'in',
        kind: 'update',
        channel: 'ws',
        dev_id: 'd1',
        path: '/htr/0/status',
        origin: { dev_id: 'd1', node_type: 'htr', addr: '0', slot: 'status', managed: null },
        body: { stemp: '23.0' },
      },
      true,
    );
    expect(ui.pokes).toEqual({ 'd1|htr/0': 2, 'd1|': 1 });
  });

  test('lost status frames preserve last known readings and seq dedupes replays', () => {
    ingest(snapshotFrame(1));
    ingest({
      type: 'frame',
      seq: 2,
      ts: '2026-12-07T00:00:02.000Z',
      dir: 'in',
      kind: 'update',
      channel: 'ws',
      dev_id: 'd1',
      path: '/htr/0/status',
      origin: { dev_id: 'd1', node_type: 'htr', addr: '0', slot: 'status', managed: null },
      body: { sync_status: 'lost' },
    });
    // Replay of an older seq is ignored.
    ingest({
      type: 'frame',
      seq: 2,
      ts: '2026-12-07T00:00:02.000Z',
      dir: 'in',
      kind: 'update',
      channel: 'ws',
      dev_id: 'd1',
      path: '/htr/0/status',
      origin: { dev_id: 'd1', node_type: 'htr', addr: '0', slot: 'status', managed: null },
      body: { mode: 'off', stemp: '5.0' },
    });

    const node = nodeOf('d1', 'htr/0');
    expect(node?.lost).toBe(true);
    expect(node?.status).toEqual({ mode: 'manual', stemp: '21.0', units: 'C' });
    expect(ui.frames).toHaveLength(2);
  });

  test('/mgr/nodes removing the selected node falls back to the box view', () => {
    ingest(snapshotFrame(1));
    selectNode('d1', 'htr/1');
    expect(ui.view).toBe('node');
    expect(ui.node).toEqual({ dev_id: 'd1', key: 'htr/1' });

    ingest({
      type: 'frame',
      seq: 2,
      ts: '2026-12-07T00:00:02.000Z',
      dir: 'in',
      kind: 'update',
      channel: 'ws',
      dev_id: 'd1',
      path: '/mgr/nodes',
      origin: { dev_id: 'd1', node_type: null, addr: null, slot: null, managed: 'mgr/nodes' },
      body: {
        nodes: [{ type: 'htr', addr: 0, name: 'Living', installed: true }],
      },
    });

    expect(nodeOf('d1', 'htr/1')).toBeNull();
    expect(ui.node).toBeNull();
    expect(ui.view).toBe('box');
  });

  test('ui.frames is capped at 2000 entries', () => {
    for (let seq = 1; seq <= 2005; seq += 1) {
      ingest({
        type: 'frame',
        seq,
        ts: '2026-12-07T00:00:00.000Z',
        dir: 'in',
        kind: 'raw',
        channel: 'ws',
      });
    }
    expect(ui.frames).toHaveLength(2000);
    expect(ui.frames[0]?.seq).toBe(6);
    expect(ui.frames.at(-1)?.seq).toBe(2005);
  });
});

describe('store write scoping, bootstrap prefill, and logout', () => {
  test('writeNode returns status and scopes errors to the active target', async () => {
    ingest(snapshotFrame(1));
    selectNode('d1', 'htr/0');

    let resolveFetch!: (res: Response) => void;
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (input: string) =>
          input === '/api/write'
            ? new Promise<Response>((resolve) => {
                resolveFetch = resolve;
              })
            : Promise.resolve(jsonResponse({ type: 'state', payload: { devices: [] } })),
      ),
    );

    const pending = writeNode('d1', 'htr/0', 'set_mode', 'auto');
    // Navigate away before the failing write finishes.
    selectNode('d1', 'htr/1');
    resolveFetch(jsonResponse({ error: 'refused' }, 400));

    expect(await pending).toBe(false);
    expect(ui.writeError).toBe('');

    // Failure while remaining on the target sets ui.writeError and clears on showStream().
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) =>
        input === '/api/write'
          ? jsonResponse({ error: 'bad value' }, 400)
          : jsonResponse({ type: 'state', payload: { devices: [] } }),
      ),
    );
    expect(await writeNode('d1', 'htr/1', 'set_mode', 'auto')).toBe(false);
    expect(ui.writeError).toBe('bad value');
    showStream();
    expect(ui.writeError).toBe('');

    selectBox('d1');
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ ok: true })),
    );
    expect(await writeNode('d1', '', 'set_away', true)).toBe(true);
  });

  test('bootstrap loads /api/account before showing Login, and logout clears state', async () => {
    ui.booting = true;
    ui.authenticated = true;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) => {
        if (input === '/api/health') {
          return jsonResponse({ authenticated: false, writes_enabled: false });
        }
        if (input === '/api/account') {
          expect(ui.booting).toBe(true);
          return jsonResponse({
            last_account: { api_name: 'api-haverland', username: 'user@example.test' },
          });
        }
        return jsonResponse({ authenticated: false });
      }),
    );

    await bootstrap();
    expect(ui.booting).toBe(false);
    expect(ui.authenticated).toBe(false);
    expect(ui.lastAccount).toEqual({
      api_name: 'api-haverland',
      username: 'user@example.test',
    });

    scheduleDrafts.set('d1|htr/0|profiles:24', { profiles: { '0': Array(24).fill(1) } });
    await logout();
    expect(ui.lastAccount).toBeNull();
    expect(scheduleDrafts.size).toBe(0);
  });

  test('reconnect probe stops retrying on 401/403 after a server restart', async () => {
    const sockets: FakeSocket[] = [];
    class FakeSocket {
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent<string>) => void) | null = null;
      onclose: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor() {
        sockets.push(this);
      }
      close(): void {}
    }
    vi.stubGlobal('WebSocket', FakeSocket);
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) =>
        input === '/api/health'
          ? new Response('unauthorized', { status: 401 })
          : jsonResponse({ type: 'state', payload: { devices: [] } }),
      ),
    );

    connect();
    expect(sockets).toHaveLength(1);
    sockets[0]!.onclose?.();

    await vi.advanceTimersByTimeAsync(600);
    expect(ui.authenticated).toBe(false);
    expect(ui.loginError).toContain('restarted');

    // No further sockets open after the session-restarted stop.
    await vi.advanceTimersByTimeAsync(20_000);
    expect(sockets).toHaveLength(1);
  });
});

describe('state recovery', () => {
  test('a state payload fills the rail when no snapshot is in the backlog', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({
          type: 'state',
          payload: {
            devices: [],
            homes: snapshotFrame().body,
          },
        }),
      ),
    );

    await refreshState();
    expect(ui.homes).toHaveLength(1);
    expect(ui.homes[0]?.devs[0]?.name).toBe('Hall Box');
    expect(ui.homes[0]?.devs[0]?.nodes).toHaveLength(2);
  });

  test('live device blocks override stale away and power limit in homes', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({
          type: 'state',
          payload: {
            homes: snapshotFrame().body,
            devices: [
              {
                dev_id: 'd1',
                name: 'Hall Box',
                connected: true,
                away: true,
                power_limit: 0,
                box_power_limit_available: true,
                model_id: null,
                sw_version: null,
                serial_number: null,
                nodes: [
                  {
                    key: 'htr/0',
                    type: 'htr',
                    addr: '0',
                    name: 'Living',
                    available: true,
                    revision: 2,
                    units: 'C',
                    target: 16,
                    setpoint_bounds: [5, 30],
                    status: { active: true, power: '1200', stemp: '16.0' },
                    setup: {},
                    prog: null,
                    version: null,
                    profile: null,
                    boost: null,
                    lock: null,
                    controls: [],
                    schedule: { kind: 'none', editable: false },
                    deadline: null,
                  },
                ],
              },
            ],
          },
        }),
      ),
    );

    await refreshState();
    const dev = ui.homes[0]?.devs[0];
    expect(dev?.away).toBe(true);
    expect(dev?.powerLimit).toBe(0);
    expect(dev?.nodes[0]?.status).toMatchObject({ active: true, power: '1200' });
  });

  test('a session record applies the server writes toggle', async () => {
    ui.writesEnabled = true;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) =>
        input === '/api/session'
          ? jsonResponse({
              type: 'session',
              app: 'test',
              library: 'test',
              started: '2026-12-07T00:00:00.000Z',
              reseller: 'helki',
              account: 'hmac-sha256:test',
              host: 'api.example.test',
              authenticated: true,
              writes_enabled: false,
            })
          : jsonResponse({ type: 'state', payload: { devices: [] } }),
      ),
    );

    await refreshSession();
    expect(ui.writesEnabled).toBe(false);
  });
});
