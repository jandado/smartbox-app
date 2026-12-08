<script lang="ts">
  import { clock } from '../lib/format';
  import { selectFrame, summaryLine, ui } from '../lib/store.svelte';
  import { channel, exchangeOf, exchangeResult } from '../lib/wire';
  import type { Frame } from '../lib/types';

  let {
    frames,
    empty = 'No frames yet.',
    follow = $bindable(true),
  }: { frames: Frame[]; empty?: string; follow?: boolean } = $props();

  let listEl = $state<HTMLDivElement | null>(null);
  const lastSeq = $derived(frames.at(-1)?.seq ?? 0);

  $effect(() => {
    if (lastSeq && follow && listEl) {
      requestAnimationFrame(() => {
        if (listEl) listEl.scrollTop = listEl.scrollHeight;
      });
    }
  });

  function onScroll(): void {
    if (!listEl) return;
    const atBottom =
      listEl.scrollHeight - listEl.scrollTop - listEl.clientHeight < 12;
    if (atBottom !== follow) follow = atBottom;
  }

  function glyph(frame: Frame): string {
    return channel(frame).label === 'rest' ? '⇄' : frame.dir === 'in' ? '▸' : '◂';
  }
</script>

<div class="recent scroll" bind:this={listEl} onscroll={onScroll}>
  {#each frames as frame (frame.seq)}
    <button
      class="rline"
      class:selected={frame.seq === ui.selected}
      onclick={() => selectFrame(frame.seq)}
      title="Show this frame in the inspector"
    >
      <span class="rt mono num">{clock(frame.ts).slice(0, 8)}</span>
      <span class="rd mono" data-dir={channel(frame).label === 'rest' ? 'rest' : frame.dir}>
        {glyph(frame)}
      </span>
      <span class="chan">
        <span class="chip" data-tone={channel(frame).tone}>{channel(frame).label}</span>
      </span>
      <span class="rs mono">{summaryLine(frame)}</span>
      <span
        class="res mono num"
        class:failed={Boolean(exchangeOf(frame)?.error)}
        title={exchangeOf(frame)?.error ?? undefined}
      >{exchangeResult(frame)}</span>
      <span class="rn mono num">#{frame.seq}</span>
    </button>
  {:else}
    <p class="dim small">{empty}</p>
  {/each}
</div>

<style>
  .recent {
    display: flex;
    flex-direction: column;
    max-height: 52vh;
    border: 1px solid var(--rule-soft);
    border-radius: var(--radius);
    overflow: auto;
  }

  .rline {
    display: grid;
    grid-template-columns: 62px 12px 58px minmax(0, 1fr) 88px 38px;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 5px 8px;
    background: none;
    border: 0;
    border-bottom: 1px solid var(--rule-soft);
    text-align: left;
    color: var(--text-dim);
    font-size: 11px;
  }

  .rline:last-child {
    border-bottom: 0;
  }

  .rline:hover {
    background: var(--bg-raised);
  }

  .rline.selected {
    background: var(--bg-raised);
    box-shadow: inset 2px 0 0 var(--accent);
  }

  .rt,
  .rn {
    color: var(--text-faint);
  }

  .rd[data-dir='in'] {
    color: var(--in);
  }

  .rd[data-dir='out'] {
    color: var(--out);
  }

  .rd[data-dir='rest'] {
    color: var(--text-faint);
  }

  .rs {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text);
  }

  .res {
    min-width: 0;
    overflow: hidden;
    text-align: right;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-faint);
  }

  .res.failed {
    color: var(--err);
  }

  .rn {
    text-align: right;
  }

  .dim {
    color: var(--text-faint);
  }

  .small {
    padding: 10px;
    font-size: 11px;
  }
</style>
