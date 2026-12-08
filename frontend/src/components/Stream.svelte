<script lang="ts">
  import {
    bursts,
    deviceOf,
    nodeTitle,
    selectFrame,
    summaryLine,
    ui,
    visibleFrames,
  } from '../lib/store.svelte';
  import { clock } from '../lib/format';
  import { channel, exchangeOf, exchangeResult } from '../lib/wire';
  import type { Frame } from '../lib/types';
  import type { KindFilter } from '../lib/store.svelte';
  import FollowToggle from './FollowToggle.svelte';

  let listEl = $state<HTMLDivElement | null>(null);
  let searchEl = $state<HTMLInputElement | null>(null);

  const frames = $derived(visibleFrames());
  const groups = $derived(bursts(frames));
  const tabSeq = $derived.by(() => {
    if (ui.selected !== null && frames.some((frame) => frame.seq === ui.selected)) {
      return ui.selected;
    }
    return frames[frames.length - 1]?.seq ?? null;
  });
  const dirs: { id: 'all' | 'in' | 'out' | 'read' | 'write'; label: string }[] = [
    { id: 'all', label: 'all' },
    { id: 'in', label: 'in' },
    { id: 'out', label: 'out' },
    { id: 'read', label: 'read' },
    { id: 'write', label: 'write' },
  ];
  const kinds: { id: KindFilter; label: string }[] = [
    { id: 'all', label: 'all' },
    { id: 'ws', label: 'ws' },
    { id: 'rest', label: 'rest' },
  ];

  function origin(frame: Frame): string {
    if (frame.kind === 'snapshot') return 'all devices';
    const devId = frame.dev_id ?? frame.origin?.dev_id;
    if (!devId) return 'account';
    const device = deviceOf(devId);
    const name = device?.name ?? 'unknown box';
    const node = nodeTitle(devId, frame.nodeKey);
    return node ? `${name} · ${node}` : name;
  }

  function outcome(frame: Frame): string {
    if (!exchangeOf(frame)) return '';
    return exchangeResult(frame);
  }

  $effect(() => {
    if (ui.focusSearch > 0 && searchEl) {
      searchEl.focus();
      searchEl.select();
    }
  });

  $effect(() => {
    // Track the tail so the list follows new frames while pinned.
    if (frames.length >= 0 && ui.follow && listEl) {
      requestAnimationFrame(() => {
        if (listEl) listEl.scrollTop = listEl.scrollHeight;
      });
    }
  });

  function onScroll(): void {
    if (!listEl) return;
    const atBottom =
      listEl.scrollHeight - listEl.scrollTop - listEl.clientHeight < 12;
    if (atBottom !== ui.follow) ui.follow = atBottom;
  }

  function moveSelection(event: KeyboardEvent, frame: Frame): void {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    event.preventDefault();
    const list = visibleFrames();
    const index = list.findIndex((item) => item.seq === frame.seq);
    if (index === -1) return;
    const next = list[Math.min(list.length - 1, Math.max(0, index + (event.key === 'ArrowDown' ? 1 : -1)))];
    if (!next) return;
    selectFrame(next.seq);
    requestAnimationFrame(() => {
      document.querySelector<HTMLElement>(`[data-seq="${next.seq}"]`)?.focus();
    });
  }
</script>

<section class="stream">
  <div class="toolbar">
    <div class="seg" role="group" aria-label="Direction">
      {#each dirs as option (option.id)}
        <button
          class="segbtn"
          class:active={ui.filters.dir === option.id}
          aria-pressed={ui.filters.dir === option.id}
          data-dir={option.id}
          onclick={() => (ui.filters.dir = option.id)}
        >
          {option.label}
        </button>
      {/each}
    </div>

    <div class="seg kinds" role="group" aria-label="Frame kind">
      {#each kinds as kind (kind.id)}
        <button
          class="segbtn"
          class:active={ui.filters.kind === kind.id}
          aria-pressed={ui.filters.kind === kind.id}
          onclick={() => (ui.filters.kind = kind.id)}
        >
          {kind.label}
        </button>
      {/each}
    </div>

    <label class="search">
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <circle cx="5.2" cy="5.2" r="3.5" fill="none" stroke="currentColor" stroke-width="1.2" />
        <path d="M7.9 7.9 10.4 10.4" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" />
      </svg>
      <input
        bind:this={searchEl}
        bind:value={ui.filters.q}
        placeholder="Filter path, node, action"
        spellcheck="false"
        aria-label="Filter frames"
      />
      {#if !ui.filters.q}
        <kbd>/</kbd>
      {/if}
    </label>

    <span class="order mono">oldest → newest</span>

    <FollowToggle bind:checked={ui.follow} />
  </div>

  <div class="head mono">
    <span>time</span>
    <span></span>
    <span>channel</span>
    <span>device · node</span>
    <span>event</span>
    <span class="right">result</span>
  </div>

  <div class="list scroll" bind:this={listEl} onscroll={onScroll}>
    {#if groups.length === 0}
      <div class="empty">
        <p class="title">
          {ui.frames.length === 0 ? 'Waiting for the socket…' : 'No frames match this filter.'}
        </p>
        {#if ui.frames.length > 0}
          <button
            class="clear"
            onclick={() => {
              ui.filters.dir = 'all';
              ui.filters.kind = 'all';
              ui.filters.q = '';
            }}
          >
            Clear filters
          </button>
        {:else}
          <p class="sub">The first snapshot arrives on connect.</p>
        {/if}
      </div>
    {:else}
      {#each groups as group, index (group.frames[0]?.seq ?? index)}
        <div class="burst">
          {#each group.frames as frame, row (frame.seq)}
            {@const ch = channel(frame)}
            <button
              class="row"
              class:selected={frame.seq === ui.selected}
              data-seq={frame.seq}
              data-dir={frame.dir}
              tabindex={frame.seq === tabSeq ? 0 : -1}
              onclick={() => selectFrame(frame.seq)}
              onkeydown={(event) => moveSelection(event, frame)}
            >
              <span class="time mono num">
                {row === 0 ? clock(group.ts).slice(0, 12) : ''}
              </span>
              <span
                class="glyph"
                data-dir={frame.channel === 'rest' ? 'rest' : frame.dir}
                aria-hidden="true"
              >
                {frame.channel === 'rest' ? '⇄' : frame.dir === 'in' ? '▸' : '◂'}
              </span>
              <span class="chan">
                <span class="chip" data-tone={ch.tone}>{ch.label}</span>
              </span>
              <span class="origin">{origin(frame)}</span>
              <span class="event">
                <span class="text">{summaryLine(frame)}</span>
              </span>
              <span
                class="ms mono num"
                class:failed={Boolean(exchangeOf(frame)?.error)}
                title={exchangeOf(frame)?.error ?? undefined}
              >{outcome(frame)}</span>
            </button>
          {/each}
        </div>
      {/each}
    {/if}
  </div>
</section>

<style>
  .stream {
    display: grid;
    grid-template-rows: auto auto minmax(0, 1fr);
    min-height: 0;
    height: 100%;
  }

  .toolbar {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 12px;
    border-bottom: 1px solid var(--rule-soft);
    background: var(--bg-panel);
  }

  .seg {
    display: flex;
    gap: 1px;
    padding: 2px;
    border: 1px solid var(--rule-soft);
    border-radius: 6px;
  }

  .segbtn {
    height: 20px;
    padding: 0 7px;
    border-radius: 4px;
    font-family: var(--mono);
    font-size: 10px;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .segbtn:hover {
    color: var(--text);
  }

  .segbtn.active {
    background: var(--bg-raised);
    color: var(--text);
    box-shadow: inset 0 0 0 1px var(--rule-soft);
  }

  .segbtn.active[data-dir='in'] {
    color: var(--in);
  }

  .segbtn.active[data-dir='out'] {
    color: var(--out);
  }

  .search {
    flex: 1;
    min-width: 100px;
    display: flex;
    align-items: center;
    gap: 6px;
    height: 24px;
    padding: 0 8px;
    border: 1px solid var(--rule-soft);
    border-radius: 6px;
    color: var(--text-faint);
    background: var(--bg);
  }

  .search:focus-within {
    border-color: var(--focus);
    box-shadow: 0 0 0 2px var(--focus);
    color: var(--text-dim);
  }

  .search input {
    flex: 1;
    min-width: 0;
    border: 0;
    outline: none;
    background: none;
    font-size: 12px;
    color: var(--text);
  }

  .search input::placeholder {
    color: var(--text-faint);
  }

  .search kbd {
    font-family: var(--mono);
    font-size: 9px;
    padding: 0 3px;
    border: 1px solid var(--rule-soft);
    border-radius: 3px;
  }

  .order {
    font-size: 10px;
    color: var(--text-faint);
    white-space: nowrap;
  }

  .head {
    display: grid;
    grid-template-columns: 74px 12px 58px minmax(120px, 0.9fr) minmax(140px, 1.3fr) 94px;
    gap: 8px;
    align-items: center;
    height: 24px;
    padding: 0 12px;
    border-bottom: 1px solid var(--rule-soft);
    background: var(--bg-panel);
    font-size: 9px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .head .right {
    text-align: right;
  }

  .list {
    min-height: 0;
    position: relative;
    padding-bottom: 12px;
  }

  .burst + .burst {
    border-top: 1px solid var(--rule-soft);
  }

  .row {
    display: grid;
    grid-template-columns: 74px 12px 58px minmax(120px, 0.9fr) minmax(140px, 1.3fr) 94px;
    gap: 8px;
    align-items: center;
    width: 100%;
    height: var(--row-h);
    padding: 0 12px;
    text-align: left;
    font-size: 12px;
    color: var(--text-dim);
    border-left: 2px solid transparent;
  }

  .row:hover {
    background: var(--bg-hover);
  }

  .row.selected {
    background: var(--bg-sel);
    border-left-color: var(--accent);
  }

  .time {
    font-size: 10.5px;
    color: var(--text-faint);
    letter-spacing: -0.01em;
    white-space: nowrap;
  }

  .row:hover .time,
  .row.selected .time {
    color: var(--text-dim);
  }

  .glyph {
    font-size: 10px;
    line-height: 1;
  }

  .glyph[data-dir='in'] {
    color: var(--in);
  }

  .glyph[data-dir='out'] {
    color: var(--out);
  }

  .glyph[data-dir='rest'] {
    color: var(--text-faint);
  }

  .chan {
    min-width: 0;
  }

  .origin {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-dim);
  }

  .event {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    color: var(--text);
  }

  .event .text {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .ms {
    min-width: 0;
    overflow: hidden;
    text-align: right;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 10px;
    color: var(--text-faint);
  }

  .ms.failed {
    color: var(--err);
  }

  .empty {
    display: grid;
    place-content: center;
    justify-items: center;
    gap: 6px;
    height: 100%;
    padding: 40px 20px;
    color: var(--text-faint);
    text-align: center;
  }

  .empty .title {
    margin: 0;
    font-size: 13px;
    color: var(--text-dim);
  }

  .empty .sub {
    margin: 0;
    font-size: 11px;
  }

  .clear {
    margin-top: 4px;
    font-family: var(--mono);
    font-size: 10.5px;
    padding: 3px 8px;
    border: 1px solid var(--rule);
    border-radius: 5px;
    color: var(--text-dim);
  }

  .clear:hover {
    color: var(--text);
    background: var(--bg-hover);
  }

  @media (max-width: 1100px) {
    .row,
    .head {
      grid-template-columns: 66px 12px 52px minmax(90px, 0.8fr) minmax(110px, 1.2fr) 88px;
    }
  }
</style>
