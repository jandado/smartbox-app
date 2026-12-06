import { describe, expect, test } from 'vitest';

import { stepPowerLimit } from '../src/lib/limits';

describe('stepPowerLimit', () => {
  test('starts from zero at the minimum, never at the step size', () => {
    expect(stepPowerLimit(0, 100, 1000, 60000)).toBe(1000);
    expect(stepPowerLimit(0, -100, 1000, 60000)).toBe(0);
  });

  test('clamps to the vendor minimum and maximum', () => {
    expect(stepPowerLimit(1000, -100, 1000, 60000)).toBe(1000);
    expect(stepPowerLimit(900, 100, 1000, 60000)).toBe(1000);
    expect(stepPowerLimit(1000, 100, 1000, 60000)).toBe(1100);
    expect(stepPowerLimit(60000, 100, 1000, 60000)).toBe(60000);
  });
});
