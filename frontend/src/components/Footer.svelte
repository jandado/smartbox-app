<script lang="ts">
  import { onMount } from 'svelte';
  import { counts, ui } from '../lib/store.svelte';
  import { duration } from '../lib/format';

  const tally = $derived(counts());
  let now = $state(Date.now());
  onMount(() => {
    const id = setInterval(() => (now = Date.now()), 1000);
    return () => clearInterval(id);
  });
  const liveFor = $derived.by(() => {
    const started = ui.session?.started;
    if (!started) return null;
    const seconds = Math.max(0, (now - Date.parse(started)) / 1000);
    return Number.isFinite(seconds) ? seconds : null;
  });
</script>

<footer class="foot">
  <div class="left mono">
    <span>{tally.total} messages</span>
    <span class="dim">·</span>
    <span>{tally.ws} ws</span>
    <span class="dim">·</span>
    <span>{tally.rest} rest</span>
    <span class="dim">·</span>
    <span>{tally.writes} writes</span>
    {#if liveFor !== null}
      <span class="dim">·</span>
      <span>live {duration(liveFor)}</span>
    {/if}
  </div>

  <div class="mid mono">
    <span>live</span>
  </div>

  <div class="right mono dim">
    {#if ui.session}
      <span>app {ui.session.app.split(' ').at(-1)}</span>
      <span>·</span>
      <span>{ui.session.library}</span>
    {/if}
  </div>
</footer>

<style>
  .foot {
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    gap: 12px;
    padding: 0 14px;
    border-top: 1px solid var(--rule);
    background: var(--bg);
    font-size: 10.5px;
    color: var(--text-dim);
    white-space: nowrap;
  }

  .left {
    display: flex;
    gap: 6px;
  }

  .mid {
    display: flex;
    gap: 8px;
    align-items: center;
    color: var(--text-faint);
  }

  .right {
    display: flex;
    gap: 6px;
    justify-content: flex-end;
  }

  .dim {
    color: var(--text-faint);
  }
</style>
