<script lang="ts">
  import {
    deviceOf,
    nodeOf,
    showStream,
    ui,
    writeNode,
  } from '../lib/store.svelte';
  import { celsius, healthLabel, nodeHealth, value } from '../lib/format';
  import { pulseOnChange } from '../lib/pulse';
  import { RECENT_LIMIT } from '../lib/constants';
  import type { NodeControl } from '../lib/types';
  import ControlRows from './ControlRows.svelte';
  import FollowToggle from './FollowToggle.svelte';
  import RecentTraffic from './RecentTraffic.svelte';
  import ScheduleEditor from './ScheduleEditor.svelte';

  const node = $derived(ui.node ? nodeOf(ui.node.dev_id, ui.node.key) : null);
  const device = $derived(ui.node ? deviceOf(ui.node.dev_id) : null);
  /** The library's own merged view, from the latest captured snapshot. */
  const snapshot = $derived(
    ui.state?.payload.devices
      .find((item) => item.dev_id === ui.node?.dev_id)
      ?.nodes.find((item) => item.key === ui.node?.key) ?? null,
  );
  const status = $derived(
    (snapshot?.status ?? node?.status ?? {}) as Record<string, unknown>,
  );
  const setup = $derived(
    (snapshot?.setup ?? node?.setup ?? {}) as Record<string, unknown>,
  );
  const factory = $derived((setup.factory_options ?? {}) as Record<string, unknown>);
  const health = $derived(node ? nodeHealth(node, device?.connected ?? false) : 'unknown');
  const profile = $derived(snapshot?.profile ?? null);
  const deadline = $derived(snapshot?.deadline ?? null);
  const boost = $derived(snapshot?.boost ?? null);
  const units = $derived(
    String(snapshot?.units ?? status.units ?? 'C').toUpperCase(),
  );
  const unitLabel = $derived(units === 'F' ? '°F' : '°C');
  // The controller's grid: 0.5 °C on a heater, 1.0 on htr_mod and Fahrenheit.
  const step = $derived(units === 'F' ? 1 : (profile?.step_c ?? 0.5));
  const range = $derived(snapshot?.setpoint_bounds ?? profile?.climate_bounds ?? null);
  const boostActive = $derived(
    snapshot?.boost?.active ?? status.boost === true,
  );
  const lock = $derived(snapshot?.lock ?? null);

  const target = $derived(snapshot?.target ?? celsius(status.stemp));
  const measured = $derived(celsius(status.mtemp));

  const controls = $derived(snapshot?.controls ?? []);
  const modeControl = $derived(
    controls.find((control) => control.id === 'mode') ?? null,
  );
  const settingControls = $derived(
    controls.filter((control) => control.group === 'settings'),
  );
  const storageControls = $derived(
    controls.filter((control) => control.group === 'storage'),
  );
  const boostControls = $derived(
    controls.filter((control) => control.group === 'boost'),
  );
  const scheduleControls = $derived(
    controls.filter((control) => control.group === 'schedule'),
  );
  const schedule = $derived(
    snapshot?.schedule ?? ({ kind: 'none', editable: false } as const),
  );

  let recentFollow = $state(true);

  const recent = $derived(
    ui.frames
      .filter(
        (frame) =>
          frame.nodeKey === ui.node?.key && frame.dev_id === ui.node?.dev_id,
      )
      .slice(-RECENT_LIMIT),
  );

  function text(raw: unknown): string {
    if (raw === null || raw === undefined || raw === '') return '—';
    return String(raw);
  }

  function onOff(raw: unknown): string {
    if (raw === true) return 'on';
    if (raw === false) return 'off';
    return '—';
  }

  function bounds(raw: [number, number] | null | undefined): string {
    if (!raw) return '—';
    return `${Math.round(raw[0])}–${Math.round(raw[1])}°`;
  }

  function boundsC(raw: [number, number] | null | undefined): string {
    if (!raw) return '—';
    if (units !== 'F') return bounds(raw);
    return `${Math.round((raw[0] * 9) / 5 + 32)}–${Math.round(
      (raw[1] * 9) / 5 + 32,
    )}°`;
  }

  const readings = $derived([
    { label: 'power', value: value('power', status.power) },
    { label: 'duty', value: value('duty', status.duty) },
    { label: 'actual duty', value: value('act_duty', status.act_duty) },
    { label: 'board', value: value('pcb_temp', status.pcb_temp) },
    { label: 'power board', value: value('power_pcb_temp', status.power_pcb_temp) },
    { label: 'presence', value: onOff(status.presence) },
    { label: 'error', value: text(status.error_code) },
    { label: 'sync', value: text(status.sync_status) },
  ]);
  const liveReadings = $derived(
    readings.filter((item) =>
      ['power', 'duty', 'board', 'presence', 'sync'].includes(item.label),
    ),
  );
  const diagnosticReadings = $derived(
    readings.filter((item) => !liveReadings.includes(item)),
  );

  const boostEnd = $derived.by(() => {
    const day = celsius(status.boost_end_day);
    const minute = celsius(status.boost_end_min);
    if (day === null || minute === null || (day === 0 && minute === 0)) return '—';
    return `day ${day} · ${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(
      minute % 60,
    ).padStart(2, '0')}`;
  });
  const stateRows = $derived(
    [
      { label: 'active', value: onOff(status.active) },
      { label: 'easy', value: onOff(status.easy) },
      { label: 'runback', value: onOff(status.runback) },
      { label: 'radiant', value: onOff(status.true_radiant_active) },
      { label: 'window', value: onOff(status.window_open) },
      { label: 'charging', value: onOff(status.charging) },
      { label: 'heating', value: onOff(status.heating) },
      { label: 'venting', value: onOff(status.venting) },
      { label: 'ventilation', value: onOff(status.ventilation) },
      { label: 'extra energy', value: onOff(status.using_extra_nrg) },
      { label: 'power fail', value: onOff(status.power_fail_det) },
      { label: 'pir presence', value: onOff(status.french_rule_pir_state) },
      { label: 'battery', value: onOff(status.low_batt) },
      { label: 'boost ends', value: boostEnd },
      {
        label: 'charge level',
        value: value('charge_level', status.current_charge_per ?? status.charge_level),
      },
      { label: 'target charge', value: value('target_charge_per', status.target_charge_per) },
    ].filter((row) => row.value !== '—'),
  );
  const setupRows = $derived(
    [
      { label: 'away mode', value: text(setup.away_mode) },
      { label: 'offset', value: text(setup.offset) },
      { label: 'auto span', value: text(setup.modified_auto_span) },
      { label: 'setup power', value: text(setup.power) },
      { label: 'power level', value: text(setup.power_level_limit) },
      { label: 'pir', value: onOff(setup.pir_enabled) },
      { label: 'anti-grippage', value: text(setup.anti_grippage) },
      { label: 'setback', value: text(setup.setback_temp) },
      { label: 'thermostat type', value: text(setup.type) },
      { label: 'revision', value: text(setup.revision) },
      { label: 'sync', value: text(setup.sync_status) },
      { label: 'units', value: text(setup.units) },
    ].filter((row) => row.value !== '—'),
  );

  const identity = $derived([
    {
      label: 'product',
      value: profile
        ? `${profile.product_code ?? '—'} · ${profile.label ?? 'unmapped'}`
        : '—',
    },
    { label: 'firmware', value: text(node?.version?.fw_version) },
    { label: 'hardware', value: text(node?.version?.hw_version) },
    { label: 'programme', value: text(profile?.programme_kind) },
    {
      label: 'capabilities',
      value:
        Object.entries(factory)
          .filter(([, item]) => item === true)
          .map(([key]) => key.replace('_available', '').replaceAll('_', ' '))
          .join(' · ') || '—',
    },
  ]);

  let tab = $state<'overview' | 'schedule' | 'details'>('overview');
  let panelEl = $state<HTMLElement | null>(null);

  function setTab(next: 'overview' | 'schedule' | 'details'): void {
    tab = next;
    panelEl?.scrollTo({ top: 0, behavior: 'smooth' });
  }

  const devId = $derived(ui.node?.dev_id ?? '');
  const nodeRef = $derived(ui.node?.key ?? '');
  const currentKey = $derived(`${devId}|${nodeRef}`);
  const busy = $derived(ui.writeBusy === currentKey);
  const canWrite = $derived(ui.writesEnabled && !busy && Boolean(ui.node));

  // One fixed slot reports the write lifecycle, so nothing appears or
  // disappears and the page cannot jump when a write is sent or settles.
  let seenKey = '';
  let wasPending = $state(false);
  let settledAt = $state(0);

  $effect(() => {
    const key = currentKey;
    const pending = deadline !== null;
    if (key !== seenKey) {
      seenKey = key;
      wasPending = pending;
      settledAt = 0;
      tab = 'overview';
      return;
    }
    if (pending) {
      wasPending = true;
      return;
    }
    if (wasPending) {
      wasPending = false;
      settledAt = Date.now();
    }
  });

  $effect(() => {
    if (!settledAt) return;
    const id = setTimeout(() => (settledAt = 0), 2600);
    return () => clearTimeout(id);
  });

  const writeState = $derived(
    busy ? 'sending' : deadline ? 'confirming' : settledAt ? 'settled' : 'idle',
  );

  function nudge(delta: number): void {
    if (!ui.node || target === null) return;
    // Snap to the controller's own grid (0.5 °C on a heater, 1.0 on htr_mod
    // and Fahrenheit); a raw 20.3 becomes 20.5 before a step.
    let next = Number((Math.round((target + delta) / step) * step).toFixed(2));
    if (range) next = Math.min(range[1], Math.max(range[0], next));
    if (next === target) return;
    void writeNode(ui.node.dev_id, ui.node.key, 'set_setpoint', next);
  }

  function toggleLock(): void {
    if (!ui.node || !lock) return;
    void writeNode(ui.node.dev_id, ui.node.key, 'set_lock', !lock.on);
  }

  function toggleBoost(): void {
    if (!ui.node) return;
    void writeNode(ui.node.dev_id, ui.node.key, 'set_boost', !boostActive);
  }

  function toggleWindow(): void {
    if (!ui.node) return;
    void writeNode(
      ui.node.dev_id,
      ui.node.key,
      'set_window_mode',
      setup.window_mode_enabled !== true,
    );
  }

  function onControlWrite(action: string, value: unknown): void {
    if (!ui.node) return;
    void writeNode(ui.node.dev_id, ui.node.key, action, value);
  }

  const limits = $derived([
    { label: 'climate', value: bounds(range) },
    { label: 'boost', value: boundsC(profile?.boost_bounds) },
    { label: 'max limit', value: boundsC(profile?.max_limit_bounds) },
  ]);
</script>

<section class="panel scroll" bind:this={panelEl}>
  {#if !ui.writesEnabled}
    <p class="notice" role="status">
      <strong>Writes are off.</strong> Arm them in the header to change these settings.
    </p>
  {/if}
  <div class="crumbs">
    <button class="back" onclick={showStream}>← stream</button>
    <span class="crumb mono">
      {device?.name ?? 'box'} / {node?.type ?? '?'} / {node?.addr ?? '?'}
    </span>
    <span class="chip" data-tone={health === 'lost' ? 'warn' : 'in'}>{healthLabel(health)}</span>
  </div>

  <div class="headline">
    <div class="big">
      <span class="figure num" use:pulseOnChange={target}>{target === null ? '—' : target.toFixed(1)}</span>
      <span class="unit">{unitLabel}</span>
      <span class="caption">target</span>
    </div>
    <div class="aside">
      <div class="now">
        <span class="figure-sm num" use:pulseOnChange={measured}>{measured === null ? '—' : measured.toFixed(1)}°</span>
        <span class="caption">measured</span>
      </div>
      <div class="meta mono" use:pulseOnChange={[status.mode, status.boost, lock?.on, status.window_open]}>
        {#if status.boost === true}
          <span class="hot">boost</span>
          <span class="sep">·</span>
          <span>base {String(status.mode ?? 'unknown')}</span>
        {:else}
          <span>{String(status.mode ?? 'unknown')}</span>
        {/if}
        <span class="sep">·</span>
        <span>{units}</span>
        {#if lock?.on}<span class="sep">·</span><span>locked</span>{/if}
        {#if status.window_open === true}<span class="sep">·</span><span class="warn">window</span>{/if}
      </div>
    </div>
  </div>

  <div class="tabsbar">
    <nav class="tabs" aria-label="Heater view">
      {#each [['overview', 'Overview'], ['schedule', 'Schedule'], ['details', 'Details']] as [id, label] (id)}
        <button class="tab" class:on={tab === id} onclick={() => setTab(id as typeof tab)}>
          {label}
        </button>
      {/each}
    </nav>
    <span class="wstatus mono" data-state={writeState} role="status" aria-live="polite">
      <span class="wdot" data-state={writeState}></span>
      {#if writeState === 'sending'}sending
      {:else if writeState === 'confirming'}confirming
      {:else if writeState === 'settled'}settled
      {/if}
    </span>
  </div>

  {#if ui.writeError}
    <p class="werr" role="alert">{ui.writeError}</p>
  {/if}

  {#if tab === 'overview'}
  <div class="setpoint">
    <span class="slabel mono">setpoint</span>
    <button
      class="step"
      onclick={() => nudge(-step)}
      disabled={!canWrite}
      aria-label="Lower the target"
      title={`${step} ${unitLabel} lower`}>−</button
    >
    <span class="sval mono num" use:pulseOnChange={target}>{target === null ? '—' : target.toFixed(1)}°</span>
    <button
      class="step"
      onclick={() => nudge(step)}
      disabled={!canWrite}
      aria-label="Raise the target"
      title={`${step} ${unitLabel} higher`}>+</button
    >
  </div>

  <div class="controls">
    <div class="modegroup">
      <span class="eyebrow">base mode</span>
      <div class="modes" role="group" aria-label="Base mode" use:pulseOnChange={modeControl?.value}>
        {#each modeControl?.options ?? [] as option (option.value)}
          <button
            class="mode"
            class:on={String(modeControl?.value) === String(option.value)}
            aria-pressed={String(modeControl?.value) === String(option.value)}
            disabled={!canWrite}
            onclick={() => modeControl && onControlWrite(modeControl.action, option.value)}
          >
            {option.label}
          </button>
        {/each}
      </div>
    </div>
    <div class="toggles">
      {#if boost?.available}
        <button
          class="toggle"
          class:on={boostActive}
          aria-pressed={boostActive}
          use:pulseOnChange={boostActive}
          disabled={!canWrite}
          onclick={toggleBoost}
          title={boost.path === 'mode'
            ? 'Full boost; overrides the base mode and uses the controller’s stored temperature and duration'
            : 'Boost; overrides the base mode through the setup and status path'}
        >
          boost
        </button>
      {:else}
        <button
          class="toggle"
          disabled
          title="This controller does not advertise a usable boost mode"
        >
          boost
        </button>
      {/if}
      {#if lock?.available}
        <button
          class="toggle"
          class:on={lock.on}
          aria-pressed={lock.on}
          use:pulseOnChange={lock?.on}
          disabled={!canWrite}
          onclick={toggleLock}
          title="Child lock"
        >
          lock
        </button>
      {/if}
      {#if controls.some((control) => control.id === 'window_mode')}
        <button
          class="toggle"
          class:on={setup.window_mode_enabled === true}
          aria-pressed={setup.window_mode_enabled === true}
          use:pulseOnChange={setup.window_mode_enabled}
          disabled={!canWrite}
          onclick={toggleWindow}
        >
          window
        </button>
      {/if}
    </div>
  </div>

  <div class="tiles">
    {#each liveReadings as item (item.label)}
      <div class="tile" use:pulseOnChange={item.value}>
        <span class="tlabel">{item.label}</span>
        <span class="tvalue mono num">{item.value}</span>
      </div>
    {/each}
  </div>

  <section class="block recent-block">
    <div class="blockhead">
      <span class="eyebrow">recent traffic</span>
      <span class="recent-meta">
        <span class="mono dim">{recent.length} latest · oldest → newest</span>
        <FollowToggle bind:checked={recentFollow} />
      </span>
    </div>
    <RecentTraffic frames={recent} bind:follow={recentFollow} empty="No frames for this node yet." />
  </section>
  {:else if tab === 'schedule'}
    <ScheduleEditor
      {schedule}
      {devId}
      nodeKey={nodeRef}
      {canWrite}
      controls={scheduleControls}
    />
  {:else}
    <div class="tiles metrics">
      {#each diagnosticReadings as item (item.label)}
        <div class="tile">
          <span class="tlabel">{item.label}</span>
          <span class="tvalue mono num">{item.value}</span>
        </div>
      {/each}
    </div>

    {#if settingControls.length || boostControls.length || storageControls.length || stateRows.length}
      <div class="details-grid">
        {#if settingControls.length || boostControls.length || storageControls.length}
          <div class="settings-col">
            {#if settingControls.length}
              <section class="block">
                <div class="eyebrow">settings</div>
                <ControlRows
                  controls={settingControls}
                  {canWrite}
                  onWrite={onControlWrite}
                />
              </section>
            {/if}

            {#if boostControls.length}
              <section class="block">
                <div class="eyebrow">boost</div>
                <ControlRows controls={boostControls} {canWrite} onWrite={onControlWrite} />
              </section>
            {/if}

            {#if storageControls.length}
              <section class="block">
                <div class="eyebrow">storage</div>
                <ControlRows controls={storageControls} {canWrite} onWrite={onControlWrite} />
              </section>
            {/if}
          </div>
        {/if}

        {#if stateRows.length}
          <section class="block state">
            <div class="eyebrow">state</div>
            <div class="state-grid">
              {#each stateRows as row (row.label)}
                <div class="kv" use:pulseOnChange={row.value}>
                  <span class="k">{row.label}</span>
                  <span class="v mono" title={row.value}>{row.value}</span>
                </div>
              {/each}
            </div>
          </section>
        {/if}
      </div>
    {/if}

    <div class="info">
      <div class="info-grid">
        <section class="block">
          <div class="eyebrow">identity</div>
          <dl class="rows">
            {#each identity as row (row.label)}
              <dt>{row.label}</dt>
              <dd class="mono" title={row.value} use:pulseOnChange={row.value}>{row.value}</dd>
            {/each}
          </dl>
        </section>

        <section class="block">
          <div class="eyebrow">limits</div>
          <dl class="rows">
            {#each limits as row (row.label)}
              <dt>{row.label}</dt>
              <dd class="mono" use:pulseOnChange={row.value}>{row.value}</dd>
            {/each}
          </dl>
        </section>

        {#if setupRows.length}
          <section class="block">
            <div class="eyebrow">setup</div>
            <dl class="rows">
              {#each setupRows as row (row.label)}
                <dt>{row.label}</dt>
                <dd class="mono">{row.value}</dd>
              {/each}
            </dl>
          </section>
        {/if}
      </div>
    </div>
  {/if}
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

  .big {
    display: flex;
    align-items: baseline;
    gap: 3px;
  }

  .figure {
    font-size: 46px;
    font-weight: 420;
    letter-spacing: -0.03em;
    line-height: 0.95;
  }

  .unit {
    font-size: 16px;
    color: var(--text-dim);
  }

  .caption {
    display: block;
    font-family: var(--mono);
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
    margin-top: 2px;
  }

  .big .caption {
    margin-left: 6px;
  }

  .aside {
    text-align: right;
  }

  .figure-sm {
    font-size: 19px;
    color: var(--in);
    letter-spacing: -0.01em;
  }

  .now .caption {
    text-align: right;
  }

  .meta {
    display: flex;
    gap: 5px;
    justify-content: flex-end;
    margin-top: 6px;
    font-size: 10px;
    color: var(--text-dim);
  }

  .sep {
    opacity: 0.5;
  }

  .hot {
    color: var(--out);
  }

  .warn {
    color: var(--warn);
  }

  .tabsbar {
    display: flex;
    align-items: center;
    gap: 12px;
    border-bottom: 1px solid var(--rule-soft);
  }

  .tabs {
    display: flex;
    flex: 1;
    align-items: center;
    gap: 2px;
  }

  .tab {
    padding: 7px 12px;
    border: 0;
    border-bottom: 2px solid transparent;
    background: none;
    color: var(--text-faint);
    font-family: var(--mono);
    font-size: 10.5px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .tab:hover {
    color: var(--text);
  }

  .tab.on {
    color: var(--text);
    border-bottom-color: var(--accent);
  }

  .setpoint {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .slabel {
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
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

  .step:disabled {
    opacity: 0.4;
    cursor: default;
  }

  .sval {
    min-width: 46px;
    text-align: center;
    font-size: 12px;
    color: var(--text);
  }

  /* Fixed width: the label changes in place, the row never reflows. */
  .wstatus {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    min-width: 86px;
    height: 18px;
    font-size: 9.5px;
    color: var(--text-faint);
  }

  .wdot {
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: transparent;
    flex: none;
  }

  .wstatus[data-state='sending'] {
    color: var(--text-dim);
  }

  .wdot[data-state='sending'] {
    background: var(--text-faint);
    animation: pulse 1.2s ease-in-out infinite;
  }

  .wstatus[data-state='confirming'] {
    color: var(--warn);
  }

  .wdot[data-state='confirming'] {
    background: var(--warn);
    animation: pulse 1.2s ease-in-out infinite;
  }

  .wstatus[data-state='settled'] {
    color: var(--ok);
  }

  .wdot[data-state='settled'] {
    background: var(--ok);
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

  .controls {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 8px 10px;
    border: 1px solid var(--rule-soft);
    border-radius: var(--radius);
    background: var(--bg-panel);
  }

  .modegroup {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }

  .modes,
  .toggles {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .mode,
  .toggle {
    height: 24px;
    padding: 0 10px;
    border: 1px solid var(--rule-soft);
    border-radius: 5px;
    background: none;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-faint);
    text-transform: lowercase;
  }

  .mode:hover:not(:disabled),
  .toggle:hover:not(:disabled) {
    color: var(--text);
  }

  .mode.on,
  .toggle.on {
    color: var(--out);
    border-color: color-mix(in oklab, var(--out) 35%, transparent);
    background: color-mix(in oklab, var(--out) 8%, transparent);
  }

  .mode:disabled,
  .toggle:disabled {
    cursor: default;
    opacity: 0.45;
  }

  .tiles {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(104px, 1fr));
    gap: 8px;
  }

  .tiles.metrics {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .tiles.metrics .tile {
    flex: 1 1 140px;
    max-width: 300px;
  }

  .tile {
    padding: 8px 10px;
    border: 1px solid var(--rule-soft);
    border-radius: var(--radius);
    background: var(--bg-panel);
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-width: 0;
  }

  .tlabel {
    font-family: var(--mono);
    font-size: 8.5px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
    white-space: nowrap;
  }

  .tvalue {
    font-size: 13px;
    color: var(--text);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .recent-block {
    display: flex;
    flex-direction: column;
    flex: 0 0 auto;
  }

  .details-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 18px 26px;
    align-items: start;
  }

  .settings-col {
    display: flex;
    flex-direction: column;
    gap: 16px;
    min-width: 0;
  }

  .state {
    min-width: 0;
  }

  .state-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 1px 18px;
  }

  .kv {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px;
    min-width: 0;
    padding: 2px 0 3px;
    border-bottom: 1px solid var(--rule-soft);
    font-size: 11px;
  }

  .k {
    color: var(--text-faint);
    white-space: nowrap;
  }

  .v {
    min-width: 0;
    color: var(--text-dim);
    text-align: right;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .info {
    padding-top: 14px;
    border-top: 1px solid var(--rule-soft);
  }

  .info-grid {
    display: grid;
    grid-template-columns: minmax(220px, 1.4fr) minmax(180px, 1fr) minmax(180px, 1fr);
    gap: 16px 24px;
  }

  @media (max-width: 1120px) {
    .info-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  .block {
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
  }

  .blockhead {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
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

  .rows {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 4px 10px;
    margin: 0;
    font-size: 11px;
  }

  .rows dt {
    color: var(--text-faint);
    white-space: nowrap;
  }

  .rows dd {
    margin: 0;
    color: var(--text-dim);
    text-align: right;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .dim {
    color: var(--text-faint);
  }
  @media (max-width: 1100px) {
    .panel {
      padding: 12px 14px 18px;
    }

    .figure {
      font-size: 38px;
    }
  }
</style>
