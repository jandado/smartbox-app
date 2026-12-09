import type {
  Change,
  ChargingSchedule,
  Frame,
  Home,
  NodeState,
  RawFrame,
  SessionInfo,
  StateRecord,
  Theme,
} from './types';
import { value } from './format';
import { exchangeOf, httpVerb, isWrite, target } from './wire';

export type KindFilter = 'all' | 'ws' | 'rest';

export interface ScheduleDrafts {
  profiles?: Record<string, number[]>;
  thermostat?: Record<string, { m: number; t: number }[]>;
  charging?: ChargingSchedule;
}

/** Unsaved schedule edits, keyed by node and grid shape; cleared on reset. */
export const scheduleDrafts = new Map<string, ScheduleDrafts>();

export interface Burst {
  ts: string;
  frames: Frame[];
}

function initialTheme(): Theme {
  try {
    const stored = localStorage.getItem('sbx.theme');
    if (stored === 'desk' || stored === 'instrument') return stored;
  } catch {
    // Storage can be unavailable; the default is fine.
  }
  return 'instrument';
}

export const ui = $state({
  session: null as SessionInfo | null,
  homes: [] as Home[],
  deviceNames: {} as Record<string, string>,
  frames: [] as Frame[],
  state: null as StateRecord | null,
  drawer: false,
  selected: null as number | null,
  view: 'stream' as 'stream' | 'node' | 'box',
  node: null as { dev_id: string; key: string } | null,
  box: null as string | null,
  filters: { dir: 'all' as 'all' | 'in' | 'out' | 'read' | 'write', q: '', kind: 'all' as KindFilter },
  authenticated: true,
  booting: true,
  writesEnabled: false,
  writeBusy: '',
  writeError: '',
  lastAccount: null as { api_name: string; username: string } | null,
  loginBusy: false,
  loginError: '',
  theme: initialTheme() as Theme,
  connection: 'connecting' as 'connecting' | 'open' | 'closed' | 'ended',
  follow: true,
  focusSearch: 0,
  /** Monotonic per-target pulse counters for the device rail. */
  pokes: {} as Record<string, number>,
});

const EQUAL = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function nodeFromEntry(entry: Record<string, unknown>): NodeState {
  const type = String(entry.type ?? '?');
  const addr = String(entry.addr ?? '?');
  return {
    key: `${type}/${addr}`,
    type,
    addr,
    name: String(entry.name ?? `${type} ${addr}`),
    installed: entry.installed !== false,
    lost: entry.lost === true,
    status: (entry.status as Record<string, unknown> | undefined) ?? null,
    setup: (entry.setup as Record<string, unknown> | undefined) ?? null,
    prog: (entry.prog as Record<string, unknown> | undefined) ?? null,
    version: (entry.version as Record<string, unknown> | undefined) ?? null,
  };
}

function pokeTarget(raw: RawFrame): void {
  // A snapshot is the initial/backlog state replacement, not a live event for
  // every node; only updates and REST exchanges poke the rail.
  if (raw.kind === 'snapshot') return;
  const devId = raw.origin?.dev_id ?? raw.dev_id;
  if (!devId) return;
  const nodeType = raw.origin?.node_type;
  const addr = raw.origin?.addr;
  const key = nodeType && addr ? `${devId}|${nodeType}/${addr}` : `${devId}|`;
  ui.pokes[key] = (ui.pokes[key] ?? 0) + 1;
}

function homesFrom(body: unknown): Home[] | null {
  if (!Array.isArray(body)) return null;
  return body.map((home: Record<string, unknown>) => ({
    name: String(home.name ?? 'Home'),
    devs: ((home.devs as Record<string, unknown>[] | undefined) ?? []).map((dev) => {
      const devId = String(dev.dev_id ?? '');
      const devData = (dev.devData as Record<string, unknown> | undefined) ?? {};
      const system = (devData.htr_system as Record<string, unknown> | undefined) ?? {};
      const rawLimit =
        (system.power_limit as Record<string, unknown> | undefined)?.power_limit ??
        system.power_limit;
      const away = (devData.away_status as Record<string, unknown> | undefined)?.away;
      const nodes = ((devData.nodes as Record<string, unknown>[] | undefined) ?? [])
        .map(nodeFromEntry)
        .filter((node) => node.installed);
      return {
        dev_id: devId,
        name: String(dev.name ?? ui.deviceNames[devId] ?? devId.slice(0, 8)),
        connected: devData.connected !== false,
        away: away === true,
        powerLimit: Number(rawLimit ?? 0) || 0,
        nodes,
      };
    }),
  }));
}

function applySnapshot(frame: Frame): void {
  const homes = homesFrom(frame.body);
  if (homes) ui.homes = homes;
}

function pruneSelection(): void {
  if (!ui.node) return;
  if (nodeOf(ui.node.dev_id, ui.node.key)) return;
  ui.node = null;
  ui.view = ui.box && deviceOf(ui.box) ? 'box' : 'stream';
}

function applyDevices(body: unknown): void {
  const devs = (body as { devs?: Record<string, unknown>[] } | null)?.devs;
  if (!Array.isArray(devs)) return;
  for (const dev of devs) {
    const id = String(dev.dev_id ?? '');
    if (!id) continue;
    ui.deviceNames[id] = String(dev.name ?? ui.deviceNames[id] ?? id.slice(0, 8));
  }
  for (const home of ui.homes) {
    for (const dev of home.devs) {
      dev.name = ui.deviceNames[dev.dev_id] ?? dev.name;
    }
  }
}

function findDevice(devId: string | null | undefined) {
  if (!devId) return null;
  for (const home of ui.homes) {
    const found = home.devs.find((dev) => dev.dev_id === devId);
    if (found) return found;
  }
  return null;
}

function diffShallow(
  previous: Record<string, unknown> | null,
  next: Record<string, unknown>,
): Change[] {
  const changes: Change[] = [];
  const keys = new Set([...Object.keys(previous ?? {}), ...Object.keys(next)]);
  for (const key of keys) {
    const before = previous?.[key];
    const after = next[key];
    if (!EQUAL(before, after)) changes.push({ key, from: before, to: after });
  }
  return changes;
}

function diffProg(previous: unknown, next: unknown): Change[] {
  const before = (previous as { prog?: Record<string, unknown> } | null)?.prog ?? {};
  const after = (next as { prog?: Record<string, unknown> } | null)?.prog ?? {};
  const changes: Change[] = [];
  for (const day of Object.keys(after)) {
    if (!EQUAL(before[day], after[day])) {
      changes.push({ key: 'prog', from: undefined, to: undefined, text: `day ${day} updated` });
    }
  }
  return changes;
}

function applyUpdate(frame: Frame): Change[] {
  const origin = frame.origin;
  const dev = findDevice(frame.dev_id ?? origin?.dev_id);
  if (!dev) return [];

  if (frame.path === '/connected') {
    const next = Boolean((frame.body as { connected?: unknown } | null)?.connected);
    const chained: Change[] = [{ key: 'connected', from: dev.connected, to: next }];
    dev.connected = next;
    return chained;
  }

  if (frame.path === '/mgr/away_status') {
    const body = (frame.body ?? {}) as { away?: unknown };
    // Away frames carry any subset of {away, enabled, forced}; a frame
    // without the flag is not evidence that away was cleared.
    if (!('away' in body)) return [];
    const next = body.away === true;
    const changes: Change[] = [{ key: 'away', from: dev.away, to: next }];
    dev.away = next;
    return changes;
  }

  if (frame.path === '/htr_system/power_limit') {
    const raw = frame.body;
    const value =
      typeof raw === 'object' && raw !== null
        ? (raw as { power_limit?: unknown }).power_limit
        : raw;
    const next = Number(value ?? 0) || 0;
    const changes: Change[] = [{ key: 'power_limit', from: dev.powerLimit, to: next }];
    dev.powerLimit = next;
    return changes;
  }

  if (frame.path === '/htr_system/setup') {
    const next = Number((frame.body as { power_limit?: unknown } | null)?.power_limit);
    if (!Number.isFinite(next)) return [];
    const changes: Change[] = [{ key: 'power_limit', from: dev.powerLimit, to: next }];
    dev.powerLimit = next;
    return changes;
  }

  if (frame.path === '/mgr/nodes') {
    const raw = (frame.body as { nodes?: unknown } | null)?.nodes;
    if (!Array.isArray(raw)) return [];
    const keys = new Set<string>();
    let malformed = false;
    const changes: Change[] = [];
    for (const item of raw) {
      if (!item || typeof item !== 'object') {
        malformed = true;
        continue;
      }
      const entry = item as Record<string, unknown>;
      if (entry.installed === false) continue;
      if (entry.type == null || entry.addr == null) {
        malformed = true;
        continue;
      }
      const key = `${String(entry.type)}/${String(entry.addr)}`;
      keys.add(key);
      const existing = dev.nodes.find((node) => node.key === key);
      if (existing) {
        const before = { installed: existing.installed, lost: existing.lost, name: existing.name };
        existing.installed = entry.installed !== false;
        existing.lost = entry.lost === true;
        if (entry.name !== undefined) existing.name = String(entry.name);
        changes.push(...diffShallow(before, { installed: existing.installed, lost: existing.lost, name: existing.name }));
      } else {
        dev.nodes.push(nodeFromEntry(entry));
        changes.push({ key, from: undefined, to: 'node added' });
      }
    }
    if (!malformed) {
      const before = dev.nodes.length;
      dev.nodes = dev.nodes.filter((node) => keys.has(node.key));
      if (dev.nodes.length !== before) {
        changes.push({ key: 'nodes', from: before, to: dev.nodes.length, text: 'node removed' });
      }
    }
    return changes;
  }

  if (!origin?.node_type || !origin.addr) return [];
  const node = dev.nodes.find((item) => item.key === `${origin.node_type}/${origin.addr}`);
  if (!node) return [];

  const slot = frame.slot;
  const body = (frame.body ?? {}) as Record<string, unknown>;

  if (slot === 'status') {
    if (body.sync_status === 'lost') {
      // A bare lost body is availability evidence, never slot data: keep the
      // last known readings until an ok frame arrives.
      const changes: Change[] = node.lost
        ? []
        : [{ key: 'lost', from: false, to: true }];
      node.lost = true;
      return changes;
    }
    const changes = diffShallow(node.status, body);
    node.lost = false;
    node.status = body;
    return changes;
  }
  if (slot === 'setup') {
    const changes = diffShallow(node.setup, body);
    node.setup = body;
    return changes;
  }
  if (slot === 'version') {
    const changes = diffShallow(node.version, body);
    node.version = body;
    return changes;
  }
  if (slot === 'prog') {
    const changes = diffProg(node.prog, body);
    node.prog = body;
    return changes;
  }
  return [];
}

let pendingStateRefresh: ReturnType<typeof setTimeout> | null = null;

function scheduleStateRefresh(): void {
  if (pendingStateRefresh !== null) return;
  pendingStateRefresh = setTimeout(() => {
    pendingStateRefresh = null;
    void refreshState();
  }, 200);
}

let lastSeq = 0;

export function ingest(raw: RawFrame, replay = false): void {
  if (typeof raw.seq === 'number') {
    if (raw.seq <= lastSeq) return; // the backlog replay after a reconnect
    lastSeq = raw.seq;
  }
  const origin = raw.origin;
  const frame: Frame = {
    ...raw,
    slot: origin?.slot ?? 'other',
    nodeKey: origin?.node_type && origin.addr ? `${origin.node_type}/${origin.addr}` : null,
    changes: [],
  };

  if (raw.kind === 'snapshot') {
    applySnapshot(frame);
    if (!replay) scheduleStateRefresh();
  } else if (raw.kind === 'update') {
    frame.changes = applyUpdate(frame);
    // Derived controls and schedules come from /api/state; refresh them after
    // the debounce so the panel matches the frame that just landed. A bulk
    // replay does one refresh at the end instead.
    if (!replay) scheduleStateRefresh();
  } else {
    const exchange = exchangeOf(raw);
    if (exchange?.method === 'get_devices') applyDevices(exchange.response);
  }

  if (!replay) pokeTarget(raw);
  pruneSelection();
  ui.frames.push(frame);
  if (ui.frames.length > 2000) {
    ui.frames.splice(0, ui.frames.length - 2000);
  }
}

export function reset(): void {
  if (pendingStateRefresh !== null) {
    clearTimeout(pendingStateRefresh);
    pendingStateRefresh = null;
  }
  stateRequest += 1;
  scheduleDrafts.clear();
  ui.homes = [];
  ui.frames = [];
  lastSeq = 0;
  ui.state = null;
  ui.selected = null;
  ui.view = 'stream';
  ui.node = null;
  ui.box = null;
  ui.deviceNames = {};
  ui.pokes = {};
}

let socket: WebSocket | null = null;
let retryTimer: ReturnType<typeof setTimeout> | null = null;
let retryDelay = 500;

function clearRetry(): void {
  if (retryTimer !== null) {
    clearTimeout(retryTimer);
    retryTimer = null;
  }
}

async function probeBeforeReconnect(): Promise<void> {
  try {
    const response = await fetch('/api/health');
    if (response.status === 401 || response.status === 403) {
      ui.authenticated = false;
      ui.lastAccount = null;
      ui.loginError =
        'The local session restarted. Open the new URL printed by smartbox-app.';
      return;
    }
    if (!response.ok) {
      scheduleReconnect();
      return;
    }
    const health = (await response.json()) as { authenticated?: boolean };
    if (!health.authenticated) {
      ui.authenticated = false;
      ui.lastAccount = null;
      return;
    }
    openSocket();
  } catch {
    scheduleReconnect();
  }
}

function scheduleReconnect(): void {
  if (retryTimer !== null || !ui.authenticated) return;
  const delay = retryDelay;
  retryDelay = Math.min(retryDelay * 2, 10_000);
  retryTimer = setTimeout(() => {
    retryTimer = null;
    if (ui.authenticated) void probeBeforeReconnect();
  }, delay);
}

function detachAndClose(): void {
  const current = socket;
  socket = null;
  if (!current) return;
  current.onopen = null;
  current.onmessage = null;
  current.onclose = null;
  current.onerror = null;
  current.close();
}

function openSocket(): void {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const current = new WebSocket(
    `${protocol}//${location.host}/ws?since=${lastSeq}`,
  );
  socket = current;
  ui.connection = 'connecting';
  current.onopen = () => {
    if (socket !== current) return;
    ui.connection = 'open';
    retryDelay = 500;
    void refreshState();
  };
  current.onmessage = (event: MessageEvent<string>) => {
    if (socket !== current) return;
    const message = JSON.parse(event.data);
    if (message.type === 'session') {
      const next = message as SessionInfo;
      // A new server session restarts seq and state; keep the backlog dedupe
      // only while the session identity is unchanged.
      if (ui.session && ui.session.started !== next.started) reset();
      ui.session = next;
      if (typeof next.writes_enabled === 'boolean') {
        ui.writesEnabled = next.writes_enabled;
      }
    } else if (message.type === 'backlog') {
      const frames = (message as { frames?: RawFrame[] }).frames ?? [];
      for (const frame of frames) ingest(frame, true);
      if (frames.length) scheduleStateRefresh();
    } else if (message.type === 'frame') {
      ingest(message as RawFrame);
    }
  };
  current.onclose = () => {
    if (socket !== current) return;
    socket = null;
    ui.connection = 'closed';
    scheduleReconnect();
  };
  current.onerror = () => {
    if (socket !== current) return;
    current.close();
  };
}

export function connect(): void {
  clearRetry();
  retryDelay = 500;
  detachAndClose();
  reset();
  openSocket();
}

export async function bootstrap(): Promise<void> {
  let authenticated = false;
  try {
    const response = await fetch('/api/health');
    const health = (await response.json()) as {
      authenticated?: boolean;
      writes_enabled?: boolean;
    };
    authenticated = Boolean(health.authenticated);
    ui.writesEnabled = Boolean(health.writes_enabled);
  } catch {
    authenticated = false;
  }
  if (!authenticated) {
    // Load the prefill before flipping to the login screen: Login captures
    // lastAccount when it mounts and has no effect to apply a later change.
    try {
      const response = await fetch('/api/account');
      if (response.ok) {
        const body = (await response.json()) as {
          last_account?: { api_name: string; username: string } | null;
        };
        ui.lastAccount = body.last_account ?? null;
      }
    } catch {
      // The login form can start empty when the prefill is unavailable.
    }
  }
  ui.authenticated = authenticated;
  ui.booting = false;
  if (authenticated) connect();
}

export async function armWrites(enabled: boolean): Promise<void> {
  ui.writeError = '';
  try {
    const response = await fetch('/api/arm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    });
    const body = (await response.json().catch(() => ({}))) as {
      writes_enabled?: boolean;
      error?: string;
    };
    if (!response.ok) {
      ui.writeError = body.error ?? `could not change the write gate (${response.status})`;
      return;
    }
    ui.writesEnabled = Boolean(body.writes_enabled);
  } catch {
    ui.writeError = 'the local server is not reachable';
  }
}

function activeTarget(): string {
  if (ui.view === 'node' && ui.node) return `${ui.node.dev_id}|${ui.node.key}`;
  if (ui.view === 'box' && ui.box) return `${ui.box}|`;
  return '';
}

export async function writeNode(
  devId: string,
  key: string,
  action: string,
  value: unknown,
): Promise<boolean> {
  const target = `${devId}|${key}`;
  ui.writeBusy = target;
  ui.writeError = '';
  try {
    const response = await fetch('/api/write', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dev_id: devId, key, action, value }),
    });
    const body = (await response.json().catch(() => ({}))) as { error?: string };
    if (!response.ok) {
      if (activeTarget() === target) {
        ui.writeError = body.error ?? `the write was refused (${response.status})`;
      }
      return false;
    }
    return true;
  } catch {
    if (activeTarget() === target) ui.writeError = 'the local server is not reachable';
    return false;
  } finally {
    if (ui.writeBusy === target) ui.writeBusy = '';
    void refreshState();
  }
}

export async function login(
  apiName: string,
  username: string,
  password: string,
): Promise<void> {
  ui.loginBusy = true;
  ui.loginError = '';
  try {
    const response = await fetch('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        api_name: apiName,
        username,
        password,
      }),
    });
    const body = (await response.json().catch(() => ({}))) as {
      error?: string;
    } & SessionInfo;
    if (!response.ok) {
      ui.loginError = body.error ?? `the server refused the login (${response.status})`;
      return;
    }
    ui.session = body;
    ui.authenticated = true;
    connect();
  } catch {
    ui.loginError = 'the local server is not reachable';
  } finally {
    ui.loginBusy = false;
  }
}

export async function logout(): Promise<void> {
  try {
    await fetch('/api/logout', { method: 'POST' });
  } catch {
    // The local server may be gone; drop the client state anyway.
  }
  clearRetry();
  detachAndClose();
  reset();
  ui.session = null;
  ui.authenticated = false;
  ui.writesEnabled = false;
  ui.connection = 'closed';
  ui.drawer = false;
  ui.loginError = '';
  ui.lastAccount = null;
}

export function reconnect(): void {
  clearRetry();
  retryDelay = 500;
  detachAndClose();
  ui.connection = 'connecting';
  openSocket();
}

export function selectFrame(seq: number | null): void {
  ui.selected = seq;
}

export function selectNode(devId: string, key: string): void {
  ui.node = { dev_id: devId, key };
  ui.box = devId;
  ui.view = 'node';
  ui.writeError = '';
  void refreshState();
}

export function selectBox(devId: string): void {
  ui.box = devId;
  ui.view = 'box';
  ui.writeError = '';
  void refreshState();
}

export function showStream(): void {
  ui.view = 'stream';
  ui.writeError = '';
}

export function openDrawer(): void {
  ui.drawer = true;
  void refreshState();
}

let stateRequest = 0;

export async function refreshState(): Promise<void> {
  const request = ++stateRequest;
  try {
    const response = await fetch('/api/state', { cache: 'no-store' });
    if (!response.ok) return;
    const state = (await response.json()) as StateRecord;
    // A slower earlier response must not overwrite a newer snapshot.
    if (request !== stateRequest) return;
    ui.state = state;
    const homes = homesFrom(state.payload.homes);
    if (homes?.length) ui.homes = homes;
    // The homes payload is the login snapshot; the device blocks carry the
    // live managed state. Apply it after the rebuild so a stale away or power
    // limit in the snapshot cannot overwrite a frame that already landed.
    for (const live of state.payload.devices ?? []) {
      const dev = findDevice(live.dev_id);
      if (!dev) continue;
      if (typeof live.away === 'boolean') dev.away = live.away;
      if (typeof live.power_limit === 'number') dev.powerLimit = live.power_limit;
      if (typeof live.connected === 'boolean') dev.connected = live.connected;
      for (const liveNode of live.nodes ?? []) {
        const node = dev.nodes.find((item) => item.key === liveNode.key);
        if (!node) continue;
        if (liveNode.status) node.status = liveNode.status;
        if (liveNode.setup) node.setup = liveNode.setup;
        if (liveNode.version) node.version = liveNode.version;
        if (liveNode.prog !== undefined) node.prog = liveNode.prog;
        if (typeof liveNode.available === 'boolean') node.lost = !liveNode.available;
        if (typeof liveNode.name === 'string') node.name = liveNode.name;
      }
    }
  } catch {
    // The live session may be closing; keep the last state.
  }
}

/**
 * Poll the session record so a slow saved-session resume, a server restart or
 * another tab arming writes reaches this page without a manual reload.
 */
export async function refreshSession(): Promise<void> {
  try {
    const response = await fetch('/api/session', { cache: 'no-store' });
    if (!response.ok) return;
    const next = (await response.json()) as SessionInfo;
    const was = ui.authenticated;
    if (typeof next.writes_enabled === 'boolean') {
      ui.writesEnabled = next.writes_enabled;
    }
    if (typeof next.authenticated === 'boolean') {
      ui.authenticated = next.authenticated;
    }
    if (ui.authenticated && !was) {
      await bootstrap();
      return;
    }
    if (!ui.authenticated && was) {
      reset();
      return;
    }
    if (ui.authenticated) {
      ui.session = next;
      void refreshState();
    }
  } catch {
    // Keep the last known session; the socket will reconnect.
  }
}

export function closeDrawer(): void {
  ui.drawer = false;
}

export function nodeOf(devId: string | null | undefined, key: string | null): NodeState | null {
  const dev = findDevice(devId);
  return dev?.nodes.find((node) => node.key === key) ?? null;
}

export function deviceOf(devId: string | null | undefined) {
  return findDevice(devId);
}

export function nodeTitle(devId: string | null | undefined, key: string | null): string {
  const node = nodeOf(devId, key);
  return node ? node.name : (key ?? '');
}

export function summaryLine(frame: Frame): string {
  const exchange = exchangeOf(frame);
  if (exchange) {
    let short = exchange.path?.split('/').filter(Boolean).at(-1)?.replaceAll('_', ' ');
    if (!short) {
      short = exchange.method
        .replace(/^get_/, '')
        .replaceAll('_', ' ');
    }
    if (exchange.method === 'get_grouped_devices') short = 'devices';
    return `${httpVerb(exchange.method)} ${short ?? '—'}`;
  }
  if (frame.changes.length > 0) {
    const first = frame.changes[0] as Change;
    if (first.text) return first.text;
    return `${first.key} ${value(first.key, first.from)} → ${value(first.key, first.to)}`;
  }
  if (frame.kind === 'snapshot') {
    const nodes = ui.homes.reduce(
      (total, home) => total + home.devs.reduce((sum, dev) => sum + dev.nodes.length, 0),
      0,
    );
    return `${ui.homes.length} home · ${nodes} nodes`;
  }
  if (frame.action) return frame.action;
  const keys = frame.body && typeof frame.body === 'object' ? Object.keys(frame.body).length : 0;
  return keys ? `${keys} keys` : '';
}

export function visibleFrames(): Frame[] {
  const { dir, q, kind } = ui.filters;
  const needle = q.trim().toLowerCase();
  const node = ui.view === 'node' ? ui.node : null;

  return ui.frames.filter((frame) => {
    const exchange = exchangeOf(frame);
    if (kind === 'rest' && !exchange) return false;
    if (kind === 'ws' && exchange) return false;
    if (dir === 'in' && (exchange || frame.dir !== 'in')) return false;
    if (dir === 'out' && (exchange || frame.dir !== 'out')) return false;
    if (dir === 'read' && (!exchange || isWrite(frame))) return false;
    if (dir === 'write' && !isWrite(frame)) return false;
    if (node && (frame.dev_id !== node.dev_id || frame.nodeKey !== node.key)) return false;
    if (needle) {
      const parts = [
        frame.path ?? '',
        frame.action ?? '',
        frame.kind,
        summaryLine(frame),
        nodeTitle(frame.dev_id, frame.nodeKey),
      ];
      if (exchange) {
        parts.push(
          exchange.method,
          exchange.error ?? 'ok',
          `${exchange.ms} ms`,
          JSON.stringify(exchange.response ?? ''),
        );
      }
      if (!parts.join(' ').toLowerCase().includes(needle)) return false;
    }
    return true;
  });
}

/** Collapse frames that arrived in one burst into a single visual group. */
export function bursts(frames: Frame[]): Burst[] {
  const groups: Burst[] = [];
  let last = Number.NEGATIVE_INFINITY;
  for (const frame of frames) {
    const moment = new Date(frame.ts).getTime();
    const current = groups.at(-1);
    if (current && moment - last < 250) current.frames.push(frame);
    else groups.push({ ts: frame.ts, frames: [frame] });
    last = moment;
  }
  return groups;
}

export function counts() {
  const rest = ui.frames.filter((frame) => exchangeOf(frame) !== null).length;
  const writes = ui.frames.filter(isWrite).length;
  return { total: ui.frames.length, ws: ui.frames.length - rest, rest, writes };
}
