/** Flash an element when the value it shows changes. */

const stamp = (value: unknown): string => {
  try {
    return JSON.stringify(value) ?? String(value);
  } catch {
    return String(value);
  }
};

export function pulseOnChange(node: HTMLElement, value: unknown) {
  let previous = stamp(value);
  let timer: ReturnType<typeof setTimeout> | null = null;
  const reduced = window.matchMedia?.(
    '(prefers-reduced-motion: reduce)',
  ).matches;

  function flash(): void {
    if (reduced) return;
    node.classList.remove('data-pulse');
    // Restart the same animation when another change lands mid-flash.
    void node.offsetWidth;
    node.classList.add('data-pulse');
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => {
      node.classList.remove('data-pulse');
      timer = null;
    }, 650);
  }

  return {
    update(next: unknown): void {
      const nextStamp = stamp(next);
      if (nextStamp === previous) return;
      previous = nextStamp;
      flash();
    },
    destroy(): void {
      if (timer) clearTimeout(timer);
      node.classList.remove('data-pulse');
    },
  };
}
