import type { ExchangePayload, RawFrame, Slot } from './types';

export interface Channel {
  label: string;
  tone: 'in' | 'out' | 'muted' | 'warn';
}

/** The server parses the wire path once and attaches `origin`, so the UI
 * only decides how to label what it points at. */
function slotOf(frame: RawFrame): Slot | null {
  return frame.origin?.slot ?? null;
}

export function exchangeOf(frame: RawFrame): ExchangePayload | null {
  if (frame.kind !== 'exchange') return null;
  const body = frame.body as Partial<ExchangePayload> | null;
  if (!body || typeof body !== 'object') return null;
  return {
    method: String(body.method ?? 'GET'),
    path: body.path == null ? null : String(body.path),
    request: body.request,
    response: body.response,
    error: body.error == null ? null : String(body.error),
    ms: Number(body.ms ?? 0),
  };
}

/** The exchange observer records the client method, not the HTTP verb. */
export function isWriteMethod(method: string): boolean {
  return method.startsWith('set_') || method === 'post';
}

export function httpVerb(method: string): string {
  return isWriteMethod(method) ? 'POST' : 'GET';
}

export function isWrite(frame: RawFrame): boolean {
  const method = exchangeOf(frame)?.method;
  return method !== undefined && isWriteMethod(method);
}

export function exchangeResult(frame: RawFrame): string {
  const exchange = exchangeOf(frame);
  if (!exchange) return '';
  const status = String(exchange.error ?? '').match(/\bstatus=(\d{3})\b/)?.[1];
  const state = exchange.error ? (status ?? 'error') : 'ok';
  const ms = exchange.ms < 1 ? '<1' : String(Math.round(exchange.ms));
  return `${state} · ${ms} ms`;
}

export function channel(frame: RawFrame): Channel {
  if (frame.kind === 'snapshot') return { label: 'snapshot', tone: 'muted' };
  if (frame.kind === 'exchange') {
    return { label: 'rest', tone: isWrite(frame) ? 'out' : 'muted' };
  }
  const slot = slotOf(frame);
  if (slot) return { label: slot, tone: frame.dir === 'out' ? 'out' : 'in' };
  return { label: 'system', tone: 'muted' };
}

/** A short, stable one-line description of what the frame points at. */
export function target(frame: RawFrame): string {
  const origin = frame.origin;
  if (origin?.node_type && origin.addr) return `${origin.node_type}/${origin.addr}`;
  if (origin?.managed) return origin.managed;
  return frame.path ?? '—';
}
