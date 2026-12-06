<script lang="ts">
  import {
    deviceOf,
    selectNode,
    showStream,
    ui,
    writeNode,
  } from '../lib/store.svelte';
  import { healthLabel, nodeHealth, value } from '../lib/format';
  import { pulseOnChange } from '../lib/pulse';
  import { POWER_LIMIT_MIN, RECENT_LIMIT } from '../lib/constants';
  import { stepPowerLimit } from '../lib/limits';
  import FollowToggle from './FollowToggle.svelte';
  import RecentTraffic from './RecentTraffic.svelte';

  const LIMIT_STEP = 100;

  const device = $derived(ui.box ? deviceOf(ui.box) : null);
  const stateDevice = $derived(
    ui.state?.payload.devices.find((item) => item.dev_id === ui.box) ?? null,
  );
  const devId = $derived(ui.box ?? '');
  const busy = $derived(ui.writeBusy === `${devId}|`);
  const limitMin = $derived(ui.state?.payload.power_limit_min ?? POWER_LIMIT_MIN);
  const limitMax = $derived(ui.state?.payload.power_limit_max ?? 60_000);
  const canWrite = $derived(ui.writesEnabled && !busy);
  const limitAvailable = $derived(stateDevice?.box_power_limit_available ?? true);
  const nodes = $derived(device?.nodes ?? []);
  const homeName = $derived(
    ui.homes.find((home) => home.devs.some((dev) => dev.dev_id === ui.box))?.name ??
      'home',
  );

  let lastLimit = $state(0);
  $effect(() => {
    if (device && device.powerLimit > 0) lastLimit = device.powerLimit;
  });

  let recentFollow = $state(true);

  const recent = $derived(
    ui.frames.filter((frame) => frame.dev_id === devId).slice(-RECENT_LIMIT),
  );

  function toggleAway(): void {
    if (!ui.box || !device) return;
    void writeNode(ui.box, '', 'set_away', !device.away);
  }

  function nudgeLimit(delta: number): void {
    if (!ui.box || !device) return;
    const next = stepPowerLimit(device.powerLimit, delta, limitMin, limitMax);
    if (next === device.powerLimit) return;
    void writeNode(ui.box, '', 'set_power_limit', next);
  }

  function toggleNoLimit(): void {
    if (!ui.box || !device) return;
    const next =
      device.powerLimit === 0 ? Math.max(limitMin, lastLimit) : 0;
    void writeNode(ui.box, '', 'set_power_limit', next);
  }
</script>

<section class="panel scroll">
  {#if !ui.writesEnabled}
    <p class="notice" role="status">
      <strong>Writes are off.</strong> Arm them in the header to change these settings.
    </p>
  {/if}
  <div class="crumbs">
    <button class="back" onclick={showStream}>← stream</button>
    <span class="crumb mono">{homeName} / box</span>
    <span class="chip" data-tone={device?.connected ? 'in' : 'warn'}>
      {device?.connected ? 'connected' : 'offline'}
    </span>
  </div>

  <div class="headline">
    <div class="titles">
      <h1>{device?.name ?? 'box'}</h1>
      <p class="sub mono">
        {nodes.length} nodes · {devId.slice(0, 8)}
      </p>
      {#if stateDevice?.model_id || stateDevice?.sw_version || stateDevice?.serial_number}
        <p class="sub mono">
          {[stateDevice.model_id, stateDevice.sw_version, stateDevice.serial_number]
            .filter(Boolean)
            .join(' · ')}
        </p>
      {/if}
    </div>
    {#if limitAvailable}
      <div class="power">
        <span class="cap mono">power limit</span>
        <div class="limit">
          <button
            class="step"
            onclick={() => nudgeLimit(-LIMIT_STEP)}
            disabled={!canWrite || (device?.powerLimit ?? 0) <= limitMin}
            aria-label="Lower the power limit">−</button
          >
          <span class="value mono num" use:pulseOnChange={device?.powerLimit}>{device?.powerLimit ?? 0} W</span>
          <button
            class="step"
            onclick={() => nudgeLimit(LIMIT_STEP)}
            disabled={!canWrite || (device?.powerLimit ?? 0) >= limitMax}
            aria-label="Raise the power limit">+</button
          >
        </div>
      </div>
    {/if}
  </div>

  <div class="controls">
    <button
      class="toggle"
      class:on={device?.away === true}
      aria-pressed={device?.away === true}
      use:pulseOnChange={device?.away}
      disabled={!canWrite}
      onclick={toggleAway}
    >
      away {device?.away ? 'on' : 'off'}
    </button>
    {#if limitAvailable}
      <button
        class="toggle"
        class:on={device?.powerLimit === 0}
        aria-pressed={device?.powerLimit === 0}
        use:pulseOnChange={device?.powerLimit === 0}
        disabled={!canWrite}
        onclick={toggleNoLimit}
      >
        no limit
      </button>
    {/if}
    {#if busy}<span class="sending mono">sending…</span>{/if}
  </div>

  {#if ui.writeError}
    <p class="werr" role="alert">{ui.writeError}</p>
  {/if}

  <section class="block">
    <div class="eyebrow">nodes</div>
    <div class="list">
      {#each nodes as node (node.key)}
        {@const health = nodeHealth(node, device?.connected ?? false)}
        <button
          class="nrow"
          onclick={() => selectNode(devId, node.key)}
          use:pulseOnChange={[node.status?.stemp, health]}
        >
          <span class="dot" data-health={health}></span>
          <span class="nname">{node.name}</span>
          <span class="nkey mono">{node.key}</span>
          <span class="ntemp mono num">{value('stemp', node.status?.stemp)}</span>
          <span class="nstate mono">{healthLabel(health)}</span>
          <span class="chev" aria-hidden="true">›</span>
        </button>
      {/each}
    </div>
  </section>

  <section class="block">
    <div class="blockhead">
      <span class="eyebrow">recent traffic</span>
      <span class="recent-meta">
        <span class="mono dim">{recent.length} latest · oldest → newest</span>
        <FollowToggle bind:checked={recentFollow} />
      </span>
    </div>
    <RecentTraffic frames={recent} bind:follow={recentFollow} empty="No frames for this box yet." />
  </section>
</section>

<style>
  .panel {
    min-width: 0;
    min-height: 0;
    height: 100%;
    padding: 14px 18px 22px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .crumbs {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .back {
    font-size: 11.5px;
    color: var(--text-dim);
    padding: 2px 6px;
    border-radius: 4px;
  }

  .back:hover {
    background: var(--bg-hover);
    color: var(--text);
  }

  .crumb {
    font-size: 10.5px;
    color: var(--text-faint);
  }

  .crumbs .chip {
    margin-left: auto;
  }

  .headline {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 20px;
  }

  h1 {
    margin: 0;
    font-size: 30px;
    font-weight: 480;
    letter-spacing: -0.02em;
  }

  .sub {
    margin: 3px 0 0;
    font-size: 10.5px;
    color: var(--text-faint);
  }

  .power {
    text-align: right;
    display: flex;
    flex-direction: column;
    gap: 5px;
    align-items: flex-end;
  }

  .cap {
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .limit {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .step {
    width: 24px;
    height: 24px;
    border: 1px solid var(--rule);
    border-radius: 5px;
    color: var(--text-dim);
    font-size: 13px;
    line-height: 1;
  }

  .step:hover:not(:disabled) {
    background: var(--bg-hover);
    color: var(--text);
  }

  .step:disabled {
    opacity: 0.4;
    cursor: default;
  }

  .value {
    min-width: 64px;
    text-align: center;
    font-size: 12px;
    color: var(--text);
  }

  .controls {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 9px 10px;
    border: 1px solid var(--rule-soft);
    border-radius: var(--radius);
    background: var(--bg-panel);
  }

  .toggle {
    height: 24px;
    padding: 0 10px;
    border: 1px solid var(--rule-soft);
    border-radius: 5px;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-faint);
  }

  .toggle.on {
    color: var(--out);
    border-color: color-mix(in oklab, var(--out) 35%, transparent);
  }

  .toggle:disabled {
    cursor: default;
  }

  .sending {
    font-size: 9.5px;
    color: var(--warn);
  }

  .werr {
    margin: 0;
    padding: 7px 10px;
    border: 1px solid color-mix(in oklab, var(--err) 40%, transparent);
    border-radius: var(--radius);
    background: color-mix(in oklab, var(--err) 10%, transparent);
    color: var(--err);
    font-size: 11px;
  }

  .block {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .blockhead {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .recent-meta {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .eyebrow {
    font-family: var(--mono);
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .list {
    display: flex;
    flex-direction: column;
    border: 1px solid var(--rule-soft);
    border-radius: var(--radius);
    overflow: hidden;
    background: var(--bg-panel);
  }

  .nrow {
    display: grid;
    grid-template-columns: 6px minmax(80px, 1fr) 58px 52px 62px 12px;
    gap: 10px;
    align-items: center;
    width: 100%;
    height: 28px;
    padding: 0 10px;
    text-align: left;
    font-size: 11.5px;
    color: var(--text);
    border-bottom: 1px solid var(--rule-soft);
  }

  .nrow:last-child {
    border-bottom: 0;
  }

  .nrow:hover {
    background: var(--bg-hover);
  }

  .dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--text-faint);
  }

  .dot[data-health='heating'] {
    background: var(--out);
  }

  .dot[data-health='idle'] {
    background: var(--in);
  }

  .dot[data-health='lost'] {
    background: var(--err);
  }

  .nname {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .nkey,
  .nstate {
    font-size: 9.5px;
    color: var(--text-faint);
  }

  .nstate {
    text-transform: lowercase;
  }

  .ntemp {
    text-align: right;
    font-size: 11px;
    color: var(--text-dim);
  }

  .chev {
    color: var(--text-faint);
    text-align: right;
  }
  .dim {
    color: var(--text-faint);
  }
</style>
