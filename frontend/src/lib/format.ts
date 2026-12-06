import type { NodeHealth, NodeState } from './types';

/** Temperature-like wire keys: the vendor sends floats as strings. */
const TEMP_KEYS = /temp|_c$/;
const POWER_KEYS = /^power$|_power$/;
const DUTY_KEYS = /duty/;

export function clock(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const hh = String(date.getHours()).padStart(2, '0');
  const mm = String(date.getMinutes()).padStart(2, '0');
  const ss = String(date.getSeconds()).padStart(2, '0');
  const ms = String(date.getMilliseconds()).padStart(3, '0');
  return `${hh}:${mm}:${ss}.${ms}`;
}

export function shortAccount(account: string): string {
  if (!account) return '';
  const tail = account.includes(':') ? account.split(':')[1] : account;
  return tail ? tail.slice(0, 6) : account.slice(0, 6);
}

export function duration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  if (minutes < 60) return `${minutes}m ${rest}s`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

function numeric(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

/** Render one wire value the way a person reads it. */
export function value(key: string, raw: unknown): string {
  if (raw === null || raw === undefined) return '—';
  if (typeof raw === 'boolean') return raw ? 'on' : 'off';

  const number = numeric(raw);
  if (number !== null) {
    if (TEMP_KEYS.test(key)) return `${number.toFixed(1)}°`;
    if (POWER_KEYS.test(key)) return `${number} W`;
    if (DUTY_KEYS.test(key)) return `${number}%`;
    return String(raw);
  }

  if (typeof raw === 'string') return raw;
  if (Array.isArray(raw)) return `[${raw.length}]`;
  if (typeof raw === 'object') return `{${Object.keys(raw as object).length}}`;
  return String(raw);
}

export function celsius(raw: unknown): number | null {
  const number = numeric(raw);
  return number === null ? null : number;
}

/**
 * The dot says what the heater is doing right now: heating, ready, or off.
 * ``active`` false in manual means "not calling for heat", which is ready —
 * grey is reserved for a node that is actually switched off.
 */
export function nodeHealth(node: NodeState, connected: boolean): NodeHealth {
  if (!node.installed || node.lost || !connected) return 'lost';
  const status = node.status;
  if (!status) return 'unknown';
  if (String(status.mode).toLowerCase() === 'off') return 'off';
  const power = numeric(status.power) ?? 0;
  if (status.active === true && power > 0) return 'heating';
  return 'idle';
}

export function healthLabel(health: NodeHealth): string {
  switch (health) {
    case 'heating':
      return 'heating';
    case 'idle':
      return 'ready';
    case 'off':
      return 'off';
    case 'lost':
      return 'lost';
    default:
      return 'no data';
  }
}
