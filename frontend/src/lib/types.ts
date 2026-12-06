export type Dir = 'in' | 'out';
export type DirFilter = 'all' | 'in' | 'out' | 'read' | 'write';
export type Slot = 'status' | 'setup' | 'prog' | 'version' | 'system' | 'other';
export type Theme = 'instrument' | 'desk';

export interface Summary {
  frames: number;
  writes: number;
  inbound: number;
  outbound: number;
  started: string;
  ended: string;
  duration_s: number;
}

export interface SessionInfo {
  type: 'session';
  app: string;
  library: string;
  started: string;
  reseller: string;
  account: string;
  host: string;
  platform?: string;
  source?: string;
  note?: string;
  authenticated?: boolean;
  writes_enabled?: boolean;
  summary?: Summary;
}

/** Where the server parsed a frame's path: the node it addresses, or the
 * box-level path the vendor uses for managed state. */
export interface FrameOrigin {
  dev_id: string | null;
  node_type: string | null;
  addr: string | null;
  slot: Slot | null;
  managed: string | null;
}

export interface ExchangePayload {
  method: string;
  path: string | null;
  request: unknown;
  response: unknown;
  error: string | null;
  ms: number;
}

export interface RawFrame {
  type: 'frame';
  seq: number;
  ts: string;
  dir: Dir;
  kind: string;
  channel?: string;
  dev_id?: string | null;
  path?: string | null;
  body?: unknown;
  raw?: unknown;
  action?: string | null;
  origin?: FrameOrigin;
  /** The server's allow-list test: this action moves a device. */
  write?: boolean;
}

export interface Change {
  key: string;
  from: unknown;
  to: unknown;
  /** Overrides the generated `key from → to` line when a value is a structure. */
  text?: string;
}

export interface Frame extends RawFrame {
  slot: Slot;
  nodeKey: string | null;
  changes: Change[];
}

export interface NodeState {
  key: string;
  type: string;
  addr: string;
  name: string;
  installed: boolean;
  lost: boolean;
  status: Record<string, unknown> | null;
  setup: Record<string, unknown> | null;
  prog: Record<string, unknown> | null;
  version: Record<string, unknown> | null;
}

export interface DeviceState {
  dev_id: string;
  name: string;
  connected: boolean;
  away: boolean;
  powerLimit: number;
  nodes: NodeState[];
}

export interface Home {
  name: string;
  devs: DeviceState[];
}

export type NodeHealth = 'heating' | 'idle' | 'off' | 'lost' | 'unknown';


/** The live session state payload. */
export interface NodeProfileBlock {
  product_code: string | null;
  label: string | null;
  programme_kind: string;
  climate_bounds: [number, number];
  max_limit_bounds: [number, number];
  boost_bounds: [number, number];
  prog_bounds: Record<string, [number, number]> | null;
  step_c?: number;
}

export interface ControlOption {
  label: string;
  value: string | number;
}

export interface NodeControl {
  id: string;
  label: string;
  kind: 'toggle' | 'select' | 'number';
  action: string;
  value: string | number | boolean | null;
  /** When set, a scalar write is sent as `{ key, value }`. */
  key?: string;
  group: string;
  options?: ControlOption[];
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  off_value?: number;
  off_label?: string;
}

export interface ChargingSlot {
  start: number | null;
  end: number | null;
}

export interface ChargingSchedule {
  active_days: number[] | null;
  slot_1: ChargingSlot | null;
  slot_2: ChargingSlot | null;
}

export interface ProfilesScheduleBlock {
  kind: 'profiles';
  editable: boolean;
  /** Ordered profile names; a wire slot is an index into this list. */
  profiles: string[];
  resolution: number | null;
  slots: number;
  week: Record<string, number[]>;
}

export interface ThermostatScheduleBlock {
  kind: 'thermostat';
  editable: boolean;
  thermostat: Record<string, { m: unknown; t: unknown }[]>;
}

export interface ChargingScheduleBlock {
  kind: 'charging';
  editable: boolean;
  charging: ChargingSchedule | null;
}

export interface NoScheduleBlock {
  kind: 'none';
  editable: false;
}

export type NodeSchedule =
  | ProfilesScheduleBlock
  | ThermostatScheduleBlock
  | ChargingScheduleBlock
  | NoScheduleBlock;

export interface StateNode {
  key: string;
  type: string;
  addr: string;
  name: string;
  available: boolean;
  revision: number;
  units: string;
  target: number | null;
  setpoint_bounds: [number, number] | null;
  status: Record<string, unknown> | null;
  setup: Record<string, unknown> | null;
  prog: Record<string, unknown> | null;
  version: Record<string, unknown> | null;
  profile: NodeProfileBlock | null;
  boost: { available: boolean; path: string | null; active?: boolean } | null;
  lock: {
    available: boolean;
    kind: string;
    on: boolean;
    endpoint: string;
  } | null;
  controls: NodeControl[];
  schedule: NodeSchedule;
  deadline: { kind: string; slot: string | null; expires_in: number } | null;
}

export interface StateDevice {
  dev_id: string;
  name: string;
  connected: boolean;
  away: boolean;
  power_limit: number;
  box_power_limit_available: boolean;
  model_id: string | null;
  sw_version: string | null;
  serial_number: string | null;
  nodes: StateNode[];
}

export interface StatePayload {
  mode: string;
  power_limit_min: number;
  power_limit_max: number;
  uptime_s: number;
  auth?: {
    expires_in_s: number | null;
    origin: string | null;
  };
  transport?: Record<string, unknown>;
  feed?: Record<string, unknown>;
  /** The last vendor device tree, kept so a late reload can fill the rail. */
  homes?: Record<string, unknown>[];
  devices: StateDevice[];
}

export interface StateRecord {
  type: 'state';
  payload: StatePayload;
}
