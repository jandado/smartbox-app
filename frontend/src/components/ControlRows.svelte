<script lang="ts">
  import { pulseOnChange } from '../lib/pulse';
  import type { NodeControl } from '../lib/types';

  let {
    controls,
    canWrite,
    onWrite,
  }: {
    controls: NodeControl[];
    canWrite: boolean;
    onWrite: (action: string, value: unknown) => void;
  } = $props();

  function same(left: unknown, right: unknown): boolean {
    return String(left) === String(right);
  }

  function decimals(control: NodeControl): number {
    if (control.unit === 'W' || control.unit?.trim() === 'min') return 0;
    if ((control.step ?? 1) < 1) return 1;
    if (control.unit?.includes('°')) return 1;
    return 0;
  }

  function display(control: NodeControl): string {
    if (
      control.off_value !== undefined &&
      Number(control.value) === control.off_value
    ) {
      return control.off_label ?? 'off';
    }
    const number = Number(control.value);
    if (!Number.isFinite(number)) return '—';
    const unit = control.unit?.trim();
    const suffix =
      unit === 'W' || unit === 'min' ? ` ${unit}` : unit === '°C' ? ' °C' : (unit ?? '');
    return `${number.toFixed(decimals(control))}${suffix}`;
  }

  function nudge(control: NodeControl, direction: number): void {
    const step = control.step ?? 1;
    const low = control.min ?? 0;
    const high = control.max ?? Number.MAX_SAFE_INTEGER;
    const off = control.off_value;
    const value = Number(control.value);
    let next: number;
    if (off !== undefined && value === off) {
      if (direction < 0) return;
      next = Math.max(low, off + step);
    } else {
      next = value + direction * step;
      if (off !== undefined && next < low) {
        onWrite(control.action, off);
        return;
      }
      next = Math.min(high, Math.max(low, next));
      next = Math.round((next - low) / step) * step + low;
    }
    next = Number(next.toFixed(2));
    if (next === value) return;
    onWrite(control.action, control.key ? { key: control.key, value: next } : next);
  }
</script>

<div class="controls-list">
  {#each controls as control (control.id)}
    <div
      class="control"
      role="group"
      aria-labelledby={`ctl-${control.id}`}
      use:pulseOnChange={control.value}
    >
      <span class="clabel" id={`ctl-${control.id}`}>{control.label}</span>

      {#if control.kind === 'toggle'}
        <button
          type="button"
          class="toggle"
          class:on={control.value === true}
          aria-pressed={control.value === true}
          disabled={!canWrite}
          onclick={() => onWrite(control.action, control.value !== true)}
        >
          {control.value === true ? 'on' : 'off'}
        </button>
      {:else if control.kind === 'select'}
        {#if (control.options?.length ?? 0) > 4}
          <select
            class="pick"
            aria-labelledby={`ctl-${control.id}`}
            disabled={!canWrite}
            value={String(control.value)}
            onchange={(event) => {
              const index = (event.currentTarget as HTMLSelectElement).selectedIndex;
              onWrite(control.action, control.options?.[index]?.value);
            }}
          >
            {#each control.options ?? [] as option (option.value)}
              <option value={String(option.value)}>{option.label}</option>
            {/each}
          </select>
        {:else}
          <div class="seg">
            {#each control.options ?? [] as option (option.value)}
              <button
                type="button"
                class="segbtn"
                class:on={same(control.value, option.value)}
                aria-pressed={same(control.value, option.value)}
                disabled={!canWrite}
                onclick={() => onWrite(control.action, option.value)}
              >
                {option.label}
              </button>
            {/each}
          </div>
        {/if}
      {:else}
        <div class="stepgroup">
          <button
            type="button"
            class="step"
            disabled={!canWrite ||
              (control.off_value !== undefined && Number(control.value) === control.off_value)}
            onclick={() => nudge(control, -1)}
            aria-label={`Lower ${control.label}`}>−</button
          >
          <span class="numval mono num">{display(control)}</span>
          <button
            type="button"
            class="step"
            disabled={!canWrite ||
              (control.max !== undefined && Number(control.value) >= control.max)}
            onclick={() => nudge(control, 1)}
            aria-label={`Raise ${control.label}`}>+</button
          >
        </div>
      {/if}
    </div>
  {/each}
</div>

<style>
  .controls-list {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .control {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    min-height: 26px;
  }

  .clabel {
    font-family: var(--mono);
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
    white-space: nowrap;
  }

  .seg {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }

  .segbtn,
  .toggle {
    height: 24px;
    padding: 0 9px;
    border: 1px solid var(--rule-soft);
    border-radius: 5px;
    background: none;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-faint);
    text-transform: lowercase;
  }

  .segbtn:hover:not(:disabled),
  .toggle:hover:not(:disabled) {
    color: var(--text);
  }

  .segbtn.on,
  .toggle.on {
    color: var(--out);
    border-color: color-mix(in oklab, var(--out) 35%, transparent);
    background: color-mix(in oklab, var(--out) 8%, transparent);
  }

  .segbtn:disabled,
  .toggle:disabled,
  .step:disabled,
  .pick:disabled {
    cursor: default;
    opacity: 0.45;
  }

  .pick {
    max-width: 180px;
    height: 26px;
    padding: 0 7px;
    border: 1px solid var(--rule-soft);
    border-radius: 5px;
    background: var(--bg-panel);
    color: var(--text-dim);
    font-family: var(--mono);
    font-size: 10px;
  }

  .stepgroup {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .step {
    width: 26px;
    height: 26px;
    border: 1px solid var(--rule);
    border-radius: 6px;
    background: var(--bg-panel);
    color: var(--text-dim);
    font-family: var(--mono);
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
  }

  .step:hover:not(:disabled) {
    background: var(--bg-hover);
    color: var(--text);
  }

  .numval {
    min-width: 64px;
    text-align: center;
    font-size: 11px;
    color: var(--text);
  }
</style>
