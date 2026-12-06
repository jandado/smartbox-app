/** Return the next box power limit, keeping 0 and the vendor minimum apart. */
export function stepPowerLimit(
  current: number,
  delta: number,
  min: number,
  max: number,
): number {
  if (current === 0) return delta > 0 ? min : 0;
  return Math.min(max, Math.max(min, current + delta));
}
