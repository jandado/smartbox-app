import { expect, test } from 'vitest';

import type { RawFrame } from '../src/lib/types';
import {
  channel,
  exchangeOf,
  exchangeResult,
  httpVerb,
  isWrite,
  isWriteMethod,
} from '../src/lib/wire';

function frame(kind: RawFrame['kind'], body: unknown): RawFrame {
  return {
    seq: 1,
    ts: '2026-12-07T00:00:00.000Z',
    dir: 'out',
    kind,
    channel: 'rest',
    body,
  } as RawFrame;
}

test('write classification follows the client method name', () => {
  expect(isWriteMethod('set_power_limit')).toBe(true);
  expect(isWriteMethod('post')).toBe(true);
  expect(isWriteMethod('get_node_status')).toBe(false);
  expect(httpVerb('set_programme')).toBe('POST');
  expect(httpVerb('get_nodes')).toBe('GET');
});

test('an exchange frame is a write only when its method writes', () => {
  const write = frame('exchange', { method: 'set_power_limit', path: 'devs/d1' });
  const read = frame('exchange', { method: 'get_nodes', path: 'devs/d1' });
  expect(isWrite(write)).toBe(true);
  expect(isWrite(read)).toBe(false);
  expect(channel(write).tone).toBe('out');
  expect(channel(read).tone).toBe('muted');
});

test('exchangeOf keeps the method and path and rejects other frames', () => {
  const exchange = exchangeOf(
    frame('exchange', {
      method: 'set_power_limit',
      path: 'devs/d1/htr/0/power_limit',
      request: ['d1'],
      response: null,
      error: null,
      ms: 3.4,
    }),
  );
  expect(exchange?.method).toBe('set_power_limit');
  expect(exchange?.path).toBe('devs/d1/htr/0/power_limit');
  expect(exchangeOf(frame('update', {}))).toBeNull();
});

test('exchangeResult labels success and failure', () => {
  const ok = frame('exchange', {
    method: 'get_nodes',
    path: 'devs/d1',
    ms: 0.4,
  });
  const failed = frame('exchange', {
    method: 'set_power_limit',
    path: 'devs/d1',
    error: 'SmartboxError: refused',
    ms: 12,
  });
  const rejected = frame('exchange', {
    method: 'get_power_limit',
    path: 'devs/d1/htr_system/power_limit',
    error: 'SmartboxError: smartbox API rejected GET devs/d1 (status=404)',
    ms: 34,
  });
  expect(exchangeResult(ok)).toBe('ok · <1 ms');
  expect(exchangeResult(failed)).toBe('error · 12 ms');
  expect(exchangeResult(rejected)).toBe('404 · 34 ms');
});
