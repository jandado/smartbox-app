import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

import { pulseOnChange } from '../src/lib/pulse';

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false })));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('pulseOnChange', () => {
  test('flashes only when the value actually changes', () => {
    const node = document.createElement('span');
    document.body.append(node);
    const action = pulseOnChange(node, 21);

    expect(node.classList.contains('data-pulse')).toBe(false);
    action.update(21);
    expect(node.classList.contains('data-pulse')).toBe(false);

    action.update(22);
    expect(node.classList.contains('data-pulse')).toBe(true);
    vi.advanceTimersByTime(700);
    expect(node.classList.contains('data-pulse')).toBe(false);

    action.destroy();
  });

  test('compares structures by content', () => {
    const node = document.createElement('div');
    const action = pulseOnChange(node, { mode: 'auto', lock: false });

    action.update({ mode: 'auto', lock: false });
    expect(node.classList.contains('data-pulse')).toBe(false);

    action.update({ mode: 'auto', lock: true });
    expect(node.classList.contains('data-pulse')).toBe(true);

    action.destroy();
  });
});
