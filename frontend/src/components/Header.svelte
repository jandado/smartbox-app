<script lang="ts">
  import {
    armWrites,
    nodeTitle,
    openDrawer,
    reconnect,
    selectBox,
    selectNode,
    showStream,
    ui,
  } from '../lib/store.svelte';

  const boxDevice = $derived(
    ui.box
      ? (ui.homes.flatMap((home) => home.devs).find((dev) => dev.dev_id === ui.box) ??
        null)
      : null,
  );
  const label = $derived(
    ui.connection === 'connecting'
      ? 'connecting'
      : ui.connection === 'open'
        ? 'live'
        : 'disconnected',
  );
</script>

<header class="bar">
  <div class="brand">
    <span class="mark" aria-hidden="true">
      <svg width="20" height="20" viewBox="0 0 20 20">
        <rect
          x="1.6"
          y="1.6"
          width="16.8"
          height="16.8"
          rx="5"
          fill="none"
          stroke="currentColor"
          stroke-width="1.3"
          opacity="0.5"
        />
        <path
          d="M7 5.8v8.4M10 5.8v8.4M13 5.8v8.4"
          stroke="currentColor"
          stroke-width="1.3"
          stroke-linecap="round"
        />
      </svg>
    </span>
    <span class="wordmark">smartbox</span>
  </div>

  <nav class="tabs" aria-label="View">
    <button class="tab" class:active={ui.view === 'stream'} aria-current={ui.view === 'stream' ? 'page' : undefined} onclick={showStream}>
      Stream
    </button>
    {#if boxDevice}
      <button
        class="tab"
        class:active={ui.view === 'box'}
        aria-current={ui.view === 'box' ? 'page' : undefined}
        onclick={() => {
          if (boxDevice) selectBox(boxDevice.dev_id);
        }}
      >
        {boxDevice.name}
      </button>
    {/if}
    {#if ui.node}
      <button
        class="tab"
        class:active={ui.view === 'node'}
        aria-current={ui.view === 'node' ? 'page' : undefined}
        onclick={() => {
          if (ui.node) selectNode(ui.node.dev_id, ui.node.key);
        }}
      >
        {nodeTitle(ui.node.dev_id, ui.node.key)}
      </button>
    {/if}
  </nav>

  <div class="right">
    {#if ui.authenticated}
      <button
        class="writes"
        data-on={ui.writesEnabled}
        role="switch"
        aria-checked={ui.writesEnabled}
        aria-label="Enable writes"
        title={ui.writesEnabled
          ? 'Writes are armed for this session. Click to disarm.'
          : 'Writes are disarmed. Click to allow writes to the heaters.'}
        onclick={() => armWrites(!ui.writesEnabled)}
      >
        <span class="track" aria-hidden="true"><span class="thumb"></span></span>
        <span class="wlabel mono">{ui.writesEnabled ? 'writes on' : 'writes off'}</span>
      </button>
      {#if ui.writeError}
        <span class="warn" role="alert" title={ui.writeError} aria-label={ui.writeError}>!</span>
      {/if}
    {:else if ui.session}
      <span class="readonly mono" title="Writes are off until armed">observe-only</span>
    {/if}

    {#if ui.connection === 'closed'}
      <button class="retry mono" onclick={reconnect} title="Reconnect the live socket">
        retry
      </button>
    {/if}

    <button
      class="conn"
      data-state={ui.connection}
      onclick={openDrawer}
      aria-expanded={ui.drawer}
      aria-label={`Session diagnostics (${label})`}
      title="Session diagnostics"
    >
      <span class="dot"></span>
      {label}
      <span class="caret" aria-hidden="true">▾</span>
    </button>

    <div class="themes" role="group" aria-label="Theme">
      <button
        class="theme"
        aria-label="Instrument theme"
        aria-pressed={ui.theme === 'instrument'}
        onclick={() => (ui.theme = 'instrument')}
      >
        <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true">
          <path
            d="M11.4 8.6A4.9 4.9 0 0 1 5.4 2.6 4.9 4.9 0 1 0 11.4 8.6Z"
            fill="currentColor"
          />
        </svg>
      </button>
      <button
        class="theme"
        aria-label="Desk theme"
        aria-pressed={ui.theme === 'desk'}
        onclick={() => (ui.theme = 'desk')}
      >
        <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true">
          <circle cx="7" cy="7" r="2.6" fill="currentColor" />
          <path
            d="M7 1v1.6M7 11.4V13M1 7h1.6M11.4 7H13M2.8 2.8l1.1 1.1M10.1 10.1l1.1 1.1M11.2 2.8l-1.1 1.1M3.9 10.1l-1.1 1.1"
            stroke="currentColor"
            stroke-width="1.1"
            stroke-linecap="round"
          />
        </svg>
      </button>
    </div>

  </div>
</header>

<style>
  .bar {
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 0 14px;
    border-bottom: 1px solid var(--rule);
    background: var(--bg);
  }

  .brand {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--accent);
  }

  .mark {
    display: grid;
    place-items: center;
    width: 22px;
    height: 22px;
  }

  .wordmark {
    color: var(--text);
    font-size: 13px;
    font-weight: 560;
    letter-spacing: 0.01em;
  }

  .tabs {
    display: flex;
    gap: 2px;
    margin-left: 8px;
  }

  .tab {
    height: 26px;
    padding: 0 10px;
    border-radius: 6px;
    color: var(--text-dim);
    font-size: 12.5px;
    transition: background 120ms ease, color 120ms ease;
  }

  .tab:hover {
    background: var(--bg-hover);
    color: var(--text);
  }

  .tab.active {
    background: var(--bg-raised);
    color: var(--text);
    box-shadow: inset 0 0 0 1px var(--rule-soft);
  }

  .right {
    margin-left: auto;
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .writes {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    height: 26px;
    padding: 0 9px 0 7px;
    border: 1px solid var(--rule-soft);
    border-radius: 999px;
    color: var(--text-dim);
    cursor: pointer;
    font-family: var(--mono);
    font-size: 10px;
    letter-spacing: 0.02em;
    transition: border-color 120ms ease, color 120ms ease;
  }

  .writes:hover {
    border-color: var(--rule);
    color: var(--text);
  }

  .writes[data-on='true'] {
    color: var(--text);
    border-color: color-mix(in oklab, var(--ok) 45%, transparent);
    background: color-mix(in oklab, var(--ok) 8%, transparent);
  }

  .track {
    position: relative;
    width: 26px;
    height: 14px;
    border-radius: 999px;
    background: var(--bg-raised);
    box-shadow: inset 0 0 0 1px var(--rule-soft);
    transition: background 120ms ease, box-shadow 120ms ease;
  }

  .thumb {
    position: absolute;
    top: 2px;
    left: 2px;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--text-faint);
    transition: transform 120ms ease, background 120ms ease;
  }

  .writes[data-on='true'] .track {
    background: color-mix(in oklab, var(--ok) 30%, transparent);
    box-shadow: inset 0 0 0 1px color-mix(in oklab, var(--ok) 55%, transparent);
  }

  .writes[data-on='true'] .thumb {
    transform: translateX(12px);
    background: var(--ok);
  }

  .wlabel {
    white-space: nowrap;
  }

  .readonly {
    color: var(--text-faint);
    font-size: 9.5px;
    letter-spacing: 0.05em;
    padding: 2px 7px;
    border: 1px dashed var(--rule);
    border-radius: 999px;
    white-space: nowrap;
  }

  .warn {
    display: grid;
    place-items: center;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    background: color-mix(in oklab, var(--warn) 20%, transparent);
    color: var(--warn);
    font-family: var(--mono);
    font-size: 10px;
    font-weight: 600;
  }

  .retry {
    cursor: pointer;
    font-size: 10px;
    color: var(--warn);
    padding: 3px 8px;
    border: 1px solid color-mix(in oklab, var(--warn) 35%, transparent);
    border-radius: 999px;
    background: none;
  }

  .retry:hover {
    color: var(--text);
    border-color: var(--rule);
  }

  .conn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
    font-family: var(--mono);
    font-size: 10.5px;
    letter-spacing: 0.02em;
    color: var(--text-dim);
    padding: 3px 8px;
    border: 1px solid var(--rule-soft);
    border-radius: 999px;
  }

  .conn .dot {
    color: var(--text-faint);
  }

  .conn[data-state='open'] .dot {
    color: var(--ok);
    animation: pulse 2.4s ease-in-out infinite;
  }

  .conn[data-state='open'] {
    color: var(--text);
  }

  .conn[data-state='connecting'] .dot {
    color: var(--warn);
    animation: pulse 1s ease-in-out infinite;
  }

  .conn[data-state='closed'] .dot,
  .conn[data-state='ended'] .dot {
    color: var(--text-faint);
  }

  .conn:hover {
    border-color: var(--rule);
    color: var(--text);
  }

  .caret {
    font-size: 8px;
    color: var(--text-faint);
    margin-left: 1px;
  }

  .conn[aria-expanded='true'] {
    border-color: var(--rule);
  }

  .themes {
    display: flex;
    gap: 1px;
    padding: 2px;
    border: 1px solid var(--rule-soft);
    border-radius: 7px;
  }

  .theme {
    display: grid;
    place-items: center;
    width: 24px;
    height: 20px;
    border-radius: 5px;
    color: var(--text-faint);
  }

  .theme:hover {
    color: var(--text);
    background: var(--bg-hover);
  }

  .theme[aria-pressed='true'] {
    color: var(--text);
    background: var(--bg-raised);
    box-shadow: inset 0 0 0 1px var(--rule-soft);
  }

</style>
