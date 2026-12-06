<script lang="ts">
  import { duration, shortAccount } from '../lib/format';
  import { openDrawer, ui } from '../lib/store.svelte';

  type Tone = 'ok' | 'warn' | 'err' | 'muted';
  interface Chip {
    label: string;
    tone: Tone;
  }

  const payload = $derived(ui.state?.payload ?? null);
  const session = $derived(ui.session);

  const tokenLabel = $derived.by(() => {
    const seconds = payload?.auth?.expires_in_s;
    if (seconds == null) return 'lifetime unknown';
    if (seconds <= 0) return 'expired';
    return `expires in ${duration(seconds)}`;
  });

  const chips = $derived.by<Chip[]>(() => {
    if (!payload) return [{ label: 'waiting for state', tone: 'muted' }];
    const transport = (payload.transport ?? {}) as Record<string, unknown>;
    const feed = (payload.feed ?? {}) as Record<string, unknown>;
    const out: Chip[] = [];
    if (transport.running !== undefined) {
      const running = transport.running === true;
      out.push({
        label: running ? 'socket up' : 'socket stopped',
        tone: running ? 'ok' : 'warn',
      });
    }
    if (feed.available !== undefined) {
      const healthy = feed.available !== false;
      out.push({
        label: healthy
          ? 'feed healthy'
          : `feed down ${duration(Number(feed.down_s ?? 0))}`,
        tone: healthy ? 'ok' : 'err',
      });
    }
    if (feed.grace_s != null) {
      out.push({ label: `grace ${duration(Number(feed.grace_s))}`, tone: 'muted' });
    }
    if (transport.last_close_code != null) {
      out.push({ label: `closed ${String(transport.last_close_code)}`, tone: 'muted' });
    }
    if (Number(transport.short_cycle_streak) > 0) {
      out.push({
        label: `${String(transport.short_cycle_streak)} short cycles`,
        tone: 'warn',
      });
    }
    if (Number(transport.auth_rejection_streak) > 0) {
      out.push({
        label: `${String(transport.auth_rejection_streak)} auth rejections`,
        tone: 'err',
      });
    }
    if (Number(feed.outages) > 0) {
      out.push({
        label: `${String(feed.outages)} outage${Number(feed.outages) === 1 ? '' : 's'}`,
        tone: 'warn',
      });
    }
    return out;
  });
</script>

<div class="sessionbar">
  <div class="identity mono">
    {#if session}
      <span class="reseller">{session.reseller}</span>
      <span class="sep">·</span>
      <span>{shortAccount(session.account)}</span>
      <span class="sep">·</span>
      <span class="host">{session.host}</span>
    {:else}
      <span class="muted">session starting</span>
    {/if}
  </div>

  <div class="chips" role="status" aria-live="polite">
    {#each chips as chip (chip.label)}
      <span class="chip" data-tone={chip.tone}>{chip.label}</span>
    {/each}
  </div>

  <div class="meta mono">
    {#if payload}
      <span>up {duration(payload.uptime_s)}</span>
      <span>token {tokenLabel}</span>
    {/if}
    <button class="details" onclick={openDrawer} aria-label="Open session diagnostics">
      details
    </button>
  </div>
</div>

<style>
  .sessionbar {
    display: flex;
    align-items: center;
    gap: 14px;
    min-width: 0;
    padding: 0 14px;
    border-bottom: 1px solid var(--rule-soft);
    background: var(--bg);
    font-size: 10px;
    color: var(--text-faint);
    white-space: nowrap;
  }

  .identity {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .identity .reseller {
    color: var(--text-dim);
  }

  .sep {
    opacity: 0.55;
  }

  .host {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .muted {
    color: var(--text-faint);
  }

  .chips {
    display: flex;
    align-items: center;
    gap: 5px;
    flex: 1;
    min-width: 0;
    overflow: hidden;
  }

  .chips .chip {
    height: 17px;
    padding: 0 5px;
    font-size: 9px;
  }

  .meta {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-left: auto;
    color: var(--text-faint);
  }

  .details {
    height: 20px;
    padding: 0 7px;
    border: 1px solid var(--rule-soft);
    border-radius: 4px;
    color: var(--text-faint);
    font-family: var(--mono);
    font-size: 9px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .details:hover {
    color: var(--text);
    border-color: var(--rule);
    background: var(--bg-hover);
  }
</style>
