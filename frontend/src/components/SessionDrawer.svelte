<script lang="ts">
  import { onMount } from 'svelte';
  import { closeDrawer, logout, ui } from '../lib/store.svelte';
  import { duration, shortAccount } from '../lib/format';

  type Tone = 'ok' | 'warn' | 'err' | 'muted';
  interface Fact {
    label: string;
    value: string;
    tone: Tone;
  }

  const snapshot = $derived(ui.state);
  const payload = $derived(snapshot?.payload ?? null);
  const session = $derived(ui.session);

  const tokenLabel = $derived.by(() => {
    const seconds = payload?.auth?.expires_in_s;
    if (seconds == null) return 'lifetime unknown';
    if (seconds <= 0) return 'expired';
    return `expires in ${duration(seconds)}`;
  });

  const facts = $derived.by<Fact[]>(() => {
    if (!payload) return [];
    const transport = (payload.transport ?? {}) as Record<string, unknown>;
    const feed = (payload.feed ?? {}) as Record<string, unknown>;
    const out: Fact[] = [];
    if (transport.running !== undefined) {
      const running = transport.running === true;
      out.push({
        label: 'socket',
        value: running ? 'up' : 'stopped',
        tone: running ? 'ok' : 'warn',
      });
    }
    if (feed.available !== undefined) {
      const healthy = feed.available !== false;
      out.push({
        label: 'feed',
        value: healthy
          ? 'healthy'
          : `down ${duration(Number(feed.down_s ?? 0))}`,
        tone: healthy ? 'ok' : 'err',
      });
    }
    if (feed.grace_s != null) {
      out.push({
        label: 'grace',
        value: duration(Number(feed.grace_s)),
        tone: 'muted',
      });
    }
    if (transport.last_close_code != null) {
      const reason = transport.last_end_reason;
      out.push({
        label: 'last close',
        value: `${String(transport.last_close_code)}${
          reason ? ` · ${String(reason)}` : ''
        }`,
        tone: 'muted',
      });
    }
    if (Number(transport.short_cycle_streak) > 0) {
      out.push({
        label: 'short cycles',
        value: String(transport.short_cycle_streak),
        tone: 'warn',
      });
    }
    if (Number(transport.auth_rejection_streak) > 0) {
      out.push({
        label: 'auth rejections',
        value: String(transport.auth_rejection_streak),
        tone: 'err',
      });
    }
    if (Number(feed.outages) > 0) {
      out.push({
        label: 'outages',
        value: String(feed.outages),
        tone: 'warn',
      });
    }
    return out;
  });

  let panel = $state<HTMLElement | null>(null);

  onMount(() => {
    const restore = document.activeElement as HTMLElement | null;
    panel?.focus();
    return () => restore?.focus();
  });

  function onKeydown(event: KeyboardEvent): void {
    if (!panel) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      closeDrawer();
      return;
    }
    if (event.key !== 'Tab') return;
    const items = Array.from(
      panel.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ),
    );
    if (items.length === 0) {
      event.preventDefault();
      panel.focus();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) return;
    const active = document.activeElement;
    if (event.shiftKey && (active === first || active === panel)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }
</script>

<svelte:window onkeydown={onKeydown} />

<div class="scrim" role="presentation" onclick={closeDrawer}></div>

<div
  class="drawer scroll"
  role="dialog"
  aria-modal="true"
  aria-label="Session diagnostics"
  tabindex="-1"
  bind:this={panel}
>
  <header class="head">
    <div class="titles">
      <div class="eyebrow">session diagnostics</div>
      <h2>{snapshot ? 'Live session' : 'No state yet'}</h2>
      <div class="sub mono">live · connection, feed and token</div>
    </div>
    <button class="close" onclick={closeDrawer} aria-label="Close session diagnostics">×</button>
  </header>

  {#if !payload}
    <p class="note">The live session has no state payload yet.</p>
  {:else}
    <section class="summary">
      {#if session}
        <div class="line mono">
          {shortAccount(session.account)} · {session.reseller} · {session.host}
        </div>
        <div class="line mono">{session.app} · {session.library}</div>
      {/if}
      <div class="line mono">
        {payload.mode} · up {duration(payload.uptime_s)} · token {tokenLabel}
      </div>
    </section>

    <section class="block">
      <div class="eyebrow">runtime</div>
      {#if facts.length > 0}
        <dl class="rows">
          {#each facts as fact (fact.label)}
            <dt>{fact.label}</dt>
            <dd class="mono" data-tone={fact.tone}>{fact.value}</dd>
          {/each}
        </dl>
      {:else}
        <p class="note">No runtime facts in this capture.</p>
      {/if}
    </section>
  {/if}

  <footer class="foot">
    <span class="mono dim">live state is read on demand</span>
    <div class="actions">
      <button
        class="logout"
        onclick={() => {
          if (window.confirm('Sign out and forget the saved session?')) {
            void logout();
          }
        }}
      >
        log out
      </button>
      <a class="export" href="/api/export" download>Export session</a>
    </div>
  </footer>
</div>

<style>
  .scrim {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.35);
    animation: fade 140ms ease;
    z-index: 20;
  }

  .drawer {
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    width: 470px;
    max-width: 92vw;
    z-index: 21;
    background: var(--bg-panel);
    border-left: 1px solid var(--rule);
    box-shadow: var(--shadow);
    padding: 16px 18px 18px;
    display: flex;
    flex-direction: column;
    gap: 14px;
    animation: slide 160ms cubic-bezier(0.2, 0.7, 0.2, 1);
  }

  @keyframes fade {
    from {
      opacity: 0;
    }
  }

  @keyframes slide {
    from {
      transform: translateX(24px);
      opacity: 0;
    }
  }

  .head {
    display: flex;
    align-items: flex-start;
    gap: 10px;
  }

  .titles {
    flex: 1;
    min-width: 0;
  }

  h2 {
    margin: 3px 0 0;
    font-size: 17px;
    font-weight: 520;
    letter-spacing: -0.01em;
  }

  .sub {
    margin-top: 2px;
    font-size: 10.5px;
    color: var(--text-faint);
  }

  .close {
    width: 24px;
    height: 24px;
    border-radius: 5px;
    color: var(--text-faint);
    font-size: 17px;
    line-height: 1;
  }

  .close:hover {
    background: var(--bg-hover);
    color: var(--text);
  }

  .eyebrow {
    font-family: var(--mono);
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .summary {
    display: flex;
    flex-direction: column;
    gap: 3px;
    padding-top: 10px;
    border-top: 1px solid var(--rule-soft);
  }

  .line {
    font-size: 10.5px;
    color: var(--text-dim);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .block {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding-top: 10px;
    border-top: 1px solid var(--rule-soft);
  }

  .rows {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: 3px 14px;
    margin: 0;
  }

  .rows dt {
    color: var(--text-faint);
    font-size: 11px;
  }

  .rows dd {
    margin: 0;
    text-align: right;
    font-size: 11px;
    color: var(--text-dim);
  }

  .rows dd[data-tone='ok'] {
    color: var(--ok);
  }

  .rows dd[data-tone='warn'] {
    color: var(--warn);
  }

  .rows dd[data-tone='err'] {
    color: var(--err);
  }

  .note {
    margin: 0;
    padding: 14px;
    border: 1px dashed var(--rule);
    border-radius: var(--radius);
    font-size: 11.5px;
    line-height: 1.55;
    color: var(--text-faint);
  }

  .foot {
    margin-top: auto;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding-top: 12px;
    border-top: 1px solid var(--rule-soft);
  }

  .dim {
    font-size: 9.5px;
    color: var(--text-faint);
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .logout,
  .export {
    height: 26px;
    padding: 0 12px;
    border: 1px solid var(--rule);
    border-radius: 5px;
    font-size: 11.5px;
    line-height: 24px;
    white-space: nowrap;
    color: var(--text-dim);
    text-decoration: none;
    display: inline-flex;
    align-items: center;
  }

  .logout:hover {
    color: var(--err);
    border-color: color-mix(in oklab, var(--err) 40%, transparent);
  }
  .export:hover {
    color: var(--text);
    border-color: var(--rule);
    background: var(--bg-hover);
  }
</style>
