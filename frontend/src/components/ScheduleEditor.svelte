<script lang="ts">
  import type {
    ChargingSchedule,
    NodeControl,
    NodeSchedule,
  } from '../lib/types';
  import { onDestroy } from 'svelte';
  import { scheduleDrafts, writeNode } from '../lib/store.svelte';
  import { ui } from '../lib/store.svelte';
  import ControlRows from './ControlRows.svelte';

  let {
    schedule,
    devId,
    nodeKey,
    canWrite,
    controls,
  }: {
    schedule: NodeSchedule;
    devId: string;
    nodeKey: string;
    canWrite: boolean;
    controls: NodeControl[];
  } = $props();

  const DAYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];

  let profileDraft = $state<Record<string, number[]> | null>(null);
  let thermostatDraft = $state<Record<string, { m: number; t: number }[]> | null>(
    null,
  );
  let chargingDraft = $state<ChargingSchedule | null>(null);
  let seen = '';
  let saveError = $state('');
  let inputError = $state('');

  function rejectInput(
    input: HTMLInputElement,
    current: string,
    message: string,
  ): void {
    inputError = message;
    input.value = current;
  }

  function draftKey(): string {
    const shape =
      schedule.kind === 'profiles'
        ? `${schedule.kind}:${schedule.slots}`
        : schedule.kind;
    return `${devId}|${nodeKey}|${shape}`;
  }

  function rememberDrafts(): void {
    if (!seen) return;
    if (profileDraft || thermostatDraft || chargingDraft) {
      scheduleDrafts.set(seen, {
        profiles: profileDraft ?? undefined,
        thermostat: thermostatDraft ?? undefined,
        charging: chargingDraft ?? undefined,
      });
    } else {
      scheduleDrafts.delete(seen);
    }
  }

  $effect(() => {
    const key = draftKey();
    if (key === seen) return;
    rememberDrafts();
    seen = key;
    const cached = scheduleDrafts.get(key);
    profileDraft = cached?.profiles ?? null;
    thermostatDraft = cached?.thermostat ?? null;
    chargingDraft = cached?.charging ?? null;
    saveError = '';
  });

  onDestroy(rememberDrafts);

  function resetDrafts(): void {
    profileDraft = null;
    thermostatDraft = null;
    chargingDraft = null;
    saveError = '';
    inputError = '';
    scheduleDrafts.delete(seen);
  }

  // --- profiles ---------------------------------------------------------

  const profileWeek = $derived(
    profileDraft ?? (schedule.kind === 'profiles' ? schedule.week : {}),
  );
  const profileSlots = $derived(
    schedule.kind === 'profiles' ? schedule.slots : 24,
  );
  const profileNames = $derived(
    schedule.kind === 'profiles' ? schedule.profiles : [],
  );
  const profileDirty = $derived(profileDraft !== null);

  function cycleSlot(day: number, slot: number): void {
    if (!canWrite || schedule.kind !== 'profiles' || !profileNames.length) return;
    const base = profileDraft ?? schedule.week;
    const key = String(day);
    const row = Array.from(
      { length: profileSlots },
      (_, index) => base[key]?.[index] ?? 0,
    );
    row[slot] = ((row[slot] ?? 0) + 1) % profileNames.length;
    profileDraft = { ...base, [key]: row };
  }

  async function saveProfiles(): Promise<void> {
    if (!profileDraft) return;
    saveError = '';
    const savingKey = seen;
    const ok = await writeNode(devId, nodeKey, 'set_schedule', profileDraft);
    if (ok) {
      scheduleDrafts.delete(savingKey);
      if (seen === savingKey) profileDraft = null;
    } else if (seen === savingKey) {
      saveError = ui.writeError || 'could not save schedule';
    }
  }

  // --- thermostat -------------------------------------------------------

  function normaliseThermostat(
    raw: Record<string, { m: unknown; t: unknown }[]>,
  ): Record<string, { m: number; t: number }[]> {
    const days: Record<string, { m: number; t: number }[]> = {};
    for (let index = 0; index < 7; index += 1) {
      const segments = raw[String(index)] ?? [];
      days[String(index)] = segments.map((segment) => ({
        m: Number.isFinite(Number(segment.m)) ? Number(segment.m) : 0,
        t: Number.isFinite(Number(segment.t)) ? Number(segment.t) : 20,
      }));
    }
    return days;
  }

  const thermostatWeek = $derived(
    thermostatDraft ??
      (schedule.kind === 'thermostat'
        ? normaliseThermostat(schedule.thermostat)
        : {}),
  );
  const thermostatDirty = $derived(thermostatDraft !== null);

  function updateSegment(
    day: number,
    index: number,
    field: 'm' | 't',
    input: HTMLInputElement,
  ): void {
    const dayKey = String(day);
    const base =
      thermostatDraft ??
      normaliseThermostat(
        schedule.kind === 'thermostat' ? schedule.thermostat : {},
      );
    const rows = [...(base[dayKey] ?? [])];
    const current = rows[index] ?? { m: 0, t: 20 };
    if (field === 'm') {
      const minute = clockToMinutes(input.value);
      if (minute === null) {
        rejectInput(
          input,
          minutesToClock(current.m),
          'Use a time between 00:00 and 24:00.',
        );
        return;
      }
      rows[index] = { ...current, m: minute };
    } else {
      const raw = input.value.trim();
      const temperature = Number(raw);
      if (raw === '' || !Number.isFinite(temperature)) {
        rejectInput(input, String(current.t), 'Enter a temperature.');
        return;
      }
      rows[index] = { ...current, t: temperature };
    }
    inputError = '';
    thermostatDraft = { ...base, [dayKey]: rows };
  }

  function addSegment(day: string): void {
    const base = thermostatDraft ?? normaliseThermostat(
      schedule.kind === 'thermostat' ? schedule.thermostat : {},
    );
    const rows = [...(base[day] ?? [])];
    const last = rows[rows.length - 1];
    rows.push({
      m: Math.min(1440, (last?.m ?? 0) + 60),
      t: last?.t ?? 20,
    });
    thermostatDraft = { ...base, [day]: rows };
  }

  function removeSegment(day: string, index: number): void {
    const base = thermostatDraft ?? normaliseThermostat(
      schedule.kind === 'thermostat' ? schedule.thermostat : {},
    );
    const rows = [...(base[day] ?? [])];
    rows.splice(index, 1);
    thermostatDraft = { ...base, [day]: rows };
  }

  async function saveThermostat(): Promise<void> {
    const days = thermostatDraft ?? normaliseThermostat(
      schedule.kind === 'thermostat' ? schedule.thermostat : {},
    );
    const sorted: Record<string, { m: number; t: number }[]> = {};
    for (const [day, rows] of Object.entries(days)) {
      sorted[day] = [...rows].sort((left, right) => left.m - right.m);
    }
    saveError = '';
    const savingKey = seen;
    const ok = await writeNode(devId, nodeKey, 'set_thermostat_schedule', sorted);
    if (ok) {
      scheduleDrafts.delete(savingKey);
      if (seen === savingKey) thermostatDraft = null;
    } else if (seen === savingKey) {
      saveError = ui.writeError || 'could not save schedule';
    }
  }

  // --- charging ---------------------------------------------------------

  const chargingValue = $derived(
    chargingDraft ??
      (schedule.kind === 'charging' ? schedule.charging : null),
  );
  const chargingDirty = $derived(chargingDraft !== null);

  function chargingBase(): ChargingSchedule {
    const existing =
      chargingDraft ??
      (schedule.kind === 'charging' ? schedule.charging : null);
    return (
      existing ?? {
        active_days: Array.from({ length: 7 }, () => 0),
        slot_1: { start: 0, end: 0 },
        slot_2: { start: 0, end: 0 },
      }
    );
  }

  function toggleDay(index: number): void {
    const base = chargingBase();
    const days = [...(base.active_days ?? Array.from({ length: 7 }, () => 0))];
    days[index] = days[index] ? 0 : 1;
    chargingDraft = { ...base, active_days: days };
  }

  function updateSlot(
    key: 'slot_1' | 'slot_2',
    field: 'start' | 'end',
    input: HTMLInputElement,
  ): void {
    const base = chargingBase();
    const current = base[key] ?? { start: 0, end: 0 };
    const minutes = clockToMinutes(input.value);
    if (minutes === null) {
      rejectInput(
        input,
        minutesToClock(current[field]),
        'Use a time between 00:00 and 24:00.',
      );
      return;
    }
    inputError = '';
    const slot = { ...current, [field]: minutes };
    chargingDraft = { ...base, [key]: slot };
  }

  async function saveCharging(): Promise<void> {
    const base = chargingBase();
    saveError = '';
    const savingKey = seen;
    const ok = await writeNode(devId, nodeKey, 'set_charging_schedule', {
      active_days: base.active_days ?? Array.from({ length: 7 }, () => 0),
      slot_1: base.slot_1 ?? { start: 0, end: 0 },
      slot_2: base.slot_2 ?? { start: 0, end: 0 },
    });
    if (ok) {
      scheduleDrafts.delete(savingKey);
      if (seen === savingKey) chargingDraft = null;
    } else if (seen === savingKey) {
      saveError = ui.writeError || 'could not save schedule';
    }
  }

  // --- shared -----------------------------------------------------------

  function minutesToClock(raw: unknown): string {
    const minutes = Number(raw);
    if (!Number.isFinite(minutes)) return '00:00';
    const bounded = Math.min(1440, Math.max(0, Math.round(minutes)));
    if (bounded === 1440) return '24:00';
    return `${String(Math.floor(bounded / 60)).padStart(2, '0')}:${String(
      bounded % 60,
    ).padStart(2, '0')}`;
  }

  function clockToMinutes(text: string): number | null {
    const match = /^(\d{1,2}):(\d{2})$/.exec(text.trim());
    if (!match) return null;
    const hours = Number(match[1]);
    const minutes = Number(match[2]);
    if (minutes > 59 || hours > 24 || (hours === 24 && minutes !== 0)) return null;
    return hours * 60 + minutes;
  }

  function onControlWrite(action: string, value: unknown): void {
    void writeNode(devId, nodeKey, action, value);
  }
</script>

{#if !canWrite}
  <p class="notice" role="status">
    <strong>Writes are off.</strong> Arm them in the header to change this schedule.
  </p>
{/if}

{#if schedule.kind === 'profiles'}
  <section class="block">
    <div class="blockhead">
      <span class="eyebrow">schedule</span>
      <div class="headtools">
        {#if schedule.resolution !== null}
          <label class="res mono">
            resolution
            <select
              disabled={!canWrite || profileDirty}
              value={String(schedule.resolution)}
              onchange={(event) =>
                onControlWrite(
                  'set_schedule_resolution',
                  Number((event.currentTarget as HTMLSelectElement).value),
                )}
            >
              <option value="0">hourly</option>
              <option value="1">half-hourly</option>
            </select>
          </label>
        {/if}
        <span class="legend mono">
          {#each profileNames as profile (profile)}
            <span class="swatch" data-profile={profile}></span>{profile}
          {/each}
        </span>
      </div>
    </div>

    <div class="heat">
      {#each DAYS as day, dayIndex (day)}
        <div class="hrow">
          <span class="dlabel mono">{day}</span>
          <div class="cells">
            {#each Array.from({ length: profileSlots }, (_, slot) => slot) as slot (slot)}
              <button
                class="cell"
                data-profile={profileNames[profileWeek[String(dayIndex)]?.[slot] ?? 0] ?? 'unknown'}
                disabled={!canWrite}
                onclick={() => cycleSlot(dayIndex, slot)}
                aria-label={`${day} ${minutesToClock(slot * (1440 / profileSlots))}–${minutesToClock((slot + 1) * (1440 / profileSlots))} ${profileNames[profileWeek[String(dayIndex)]?.[slot] ?? 0] ?? 'unknown'}`}
                title={`${day} ${minutesToClock(slot * (1440 / profileSlots))}–${minutesToClock((slot + 1) * (1440 / profileSlots))}`}
              ></button>
            {/each}
          </div>
        </div>
      {/each}
    </div>

    <div class="schedule-actions">
      <button class="save" disabled={!canWrite || !profileDirty} onclick={saveProfiles}>
        save schedule
      </button>
      <button class="reset" disabled={!profileDirty} onclick={resetDrafts}>
        reset
      </button>
      {#if profileDirty}<span class="dirty mono">unsaved</span>{/if}
      {#if saveError || inputError}<span class="error mono" role="alert">{inputError || saveError}</span>{/if}
    </div>

    {#if controls.length}
      <ControlRows controls={controls} canWrite={canWrite} onWrite={onControlWrite} />
    {/if}
  </section>
{:else if schedule.kind === 'thermostat'}
  <section class="block">
    <div class="blockhead">
      <span class="eyebrow">thermostat schedule</span>
      <span class="mono dim">segment end · temperature</span>
    </div>

    <div class="thermo">
      {#each DAYS as day, dayIndex (day)}
        <div class="tday">
          <span class="dlabel mono">{day}</span>
          <div class="tsegs">
            {#each thermostatWeek[String(dayIndex)] ?? [] as segment, index (index)}
              <div class="tseg">
                <input
                  class="tinput mono"
                  type="text"
                  value={minutesToClock(segment.m)}
                  disabled={!canWrite}
                  onchange={(event) =>
                    updateSegment(
                      dayIndex,
                      index,
                      'm',
                      event.currentTarget as HTMLInputElement,
                    )}
                  aria-label={`${day} segment end`}
                />
                <input
                  class="tinput num"
                  type="number"
                  step="0.5"
                  value={segment.t}
                  disabled={!canWrite}
                  onchange={(event) =>
                    updateSegment(
                      dayIndex,
                      index,
                      't',
                      event.currentTarget as HTMLInputElement,
                    )}
                  aria-label={`${day} segment temperature`}
                />
                <button
                  class="mini"
                  disabled={!canWrite}
                  onclick={() => removeSegment(String(dayIndex), index)}
                  aria-label={`Remove ${day} segment`}>×</button
                >
              </div>
            {/each}
            <button
              class="mini add"
              disabled={!canWrite}
              onclick={() => addSegment(String(dayIndex))}>+ segment</button
            >
          </div>
        </div>
      {/each}
    </div>

    <div class="schedule-actions">
      <button class="save" disabled={!canWrite || !thermostatDirty} onclick={saveThermostat}>
        save schedule
      </button>
      <button class="reset" disabled={!thermostatDirty} onclick={resetDrafts}>
        reset
      </button>
      {#if thermostatDirty}<span class="dirty mono">unsaved</span>{/if}
      {#if saveError || inputError}<span class="error mono" role="alert">{inputError || saveError}</span>{/if}
    </div>
  </section>
{:else if schedule.kind === 'charging'}
  <section class="block">
    <div class="blockhead">
      <span class="eyebrow">charging schedule</span>
      <span class="mono dim">valley slots</span>
    </div>

    <div class="charging">
      <div class="days">
        {#each DAYS as day, index (day)}
          <button
            class="daybtn mono"
            class:on={(chargingValue?.active_days ?? [])[index] === 1}
            aria-pressed={(chargingValue?.active_days ?? [])[index] === 1}
            disabled={!canWrite}
            onclick={() => toggleDay(index)}
          >
            {day}
          </button>
        {/each}
      </div>
      {#each [['slot_1', 'slot 1'], ['slot_2', 'slot 2']] as [key, label] (key)}
        <div class="slotrow">
          <span class="dlabel mono">{label}</span>
          <input
            class="tinput mono"
            type="text"
            value={minutesToClock(chargingValue?.[key as 'slot_1' | 'slot_2']?.start ?? 0)}
            disabled={!canWrite}
            onchange={(event) =>
              updateSlot(
                key as 'slot_1' | 'slot_2',
                'start',
                (event.currentTarget as HTMLInputElement),
              )}
            aria-label={`${label} start`}
          />
          <span class="dim mono">to</span>
          <input
            class="tinput mono"
            type="text"
            value={minutesToClock(chargingValue?.[key as 'slot_1' | 'slot_2']?.end ?? 0)}
            disabled={!canWrite}
            onchange={(event) =>
              updateSlot(
                key as 'slot_1' | 'slot_2',
                'end',
                (event.currentTarget as HTMLInputElement),
              )}
            aria-label={`${label} end`}
          />
        </div>
      {/each}
    </div>

    <div class="schedule-actions">
      <button class="save" disabled={!canWrite || !chargingDirty} onclick={saveCharging}>
        save charging
      </button>
      <button class="reset" disabled={!chargingDirty} onclick={resetDrafts}>
        reset
      </button>
      {#if chargingDirty}<span class="dirty mono">unsaved</span>{/if}
      {#if saveError || inputError}<span class="error mono" role="alert">{inputError || saveError}</span>{/if}
    </div>
  </section>
{:else}
  <p class="dim small">This node has no schedule.</p>
{/if}

<style>
  .block {
    display: flex;
    flex-direction: column;
    gap: 10px;
    min-width: 0;
  }

  .blockhead {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }

  .headtools {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .eyebrow {
    font-family: var(--mono);
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .legend {
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 9px;
    color: var(--text-faint);
  }

  .res {
    display: flex;
    align-items: center;
    gap: 5px;
    font-size: 9px;
    color: var(--text-faint);
    text-transform: uppercase;
  }

  .res select {
    height: 22px;
    border: 1px solid var(--rule-soft);
    border-radius: 4px;
    background: var(--bg-panel);
    color: var(--text-dim);
    font-family: var(--mono);
    font-size: 9.5px;
  }

  .swatch {
    width: 7px;
    height: 7px;
    border-radius: 2px;
    margin-left: 6px;
  }

  .heat {
    display: flex;
    flex-direction: column;
    gap: 5px;
  }

  .hrow {
    display: grid;
    grid-template-columns: 34px 1fr;
    align-items: center;
    gap: 10px;
  }

  .dlabel {
    font-size: 9.5px;
    color: var(--text-faint);
    text-transform: uppercase;
  }

  .cells {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: 1fr;
    gap: 2px;
  }

  .cell {
    height: clamp(14px, 2.2vh, 22px);
    border: 0;
    border-radius: 2px;
    background: var(--bg-raised);
    padding: 0;
  }

  .cell:disabled {
    cursor: default;
  }

  .cell[data-profile='off'],
  .swatch[data-profile='off'] {
    background: var(--bg-raised);
  }

  .cell[data-profile='frost'],
  .swatch[data-profile='frost'] {
    background: color-mix(in oklab, var(--in) 42%, var(--bg));
  }

  .cell[data-profile='eco'],
  .swatch[data-profile='eco'] {
    background: color-mix(in oklab, var(--in) 72%, var(--bg));
  }

  .cell[data-profile='comfort'],
  .swatch[data-profile='comfort'] {
    background: var(--out);
  }

  .cell[data-profile='unknown'],
  .swatch[data-profile='unknown'] {
    background: var(--warn);
  }

  .schedule-actions {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .save,
  .reset {
    height: 24px;
    padding: 0 10px;
    border: 1px solid var(--rule-soft);
    border-radius: 5px;
    background: none;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-faint);
  }

  .save:not(:disabled) {
    color: var(--out);
    border-color: color-mix(in oklab, var(--out) 35%, transparent);
  }

  .save:disabled,
  .reset:disabled,
  .tinput:disabled,
  .mini:disabled,
  .daybtn:disabled {
    opacity: 0.4;
    cursor: default;
  }

  .dirty {
    font-size: 9px;
    color: var(--warn);
  }

  .error {
    font-size: 9px;
    color: var(--err);
  }

  .thermo {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  .tday {
    display: grid;
    grid-template-columns: 34px 1fr;
    gap: 10px;
    align-items: start;
  }

  .tsegs {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .tseg {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .tinput {
    height: 24px;
    padding: 0 6px;
    border: 1px solid var(--rule-soft);
    border-radius: 4px;
    background: var(--bg-panel);
    color: var(--text-dim);
    font-family: var(--mono);
    font-size: 10px;
  }

  .tinput[type='number'] {
    width: 74px;
  }

  .mini {
    height: 24px;
    min-width: 24px;
    border: 1px solid var(--rule-soft);
    border-radius: 4px;
    background: none;
    color: var(--text-faint);
    font-family: var(--mono);
    font-size: 11px;
  }

  .mini.add {
    align-self: flex-start;
    padding: 0 8px;
  }

  .charging {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .days {
    display: flex;
    gap: 4px;
  }

  .daybtn {
    height: 24px;
    padding: 0 9px;
    border: 1px solid var(--rule-soft);
    border-radius: 5px;
    background: none;
    font-size: 10px;
    color: var(--text-faint);
  }

  .daybtn.on {
    color: var(--out);
    border-color: color-mix(in oklab, var(--out) 35%, transparent);
    background: color-mix(in oklab, var(--out) 8%, transparent);
  }

  .slotrow {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .slotrow .dlabel {
    width: 40px;
  }

  .dim {
    color: var(--text-faint);
  }

  .small {
    font-size: 11px;
  }
</style>
