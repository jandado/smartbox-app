<script lang="ts">
  import { selectBox, selectNode, ui } from '../lib/store.svelte';
  import { healthLabel, nodeHealth, value } from '../lib/format';
  import type { StateNode } from '../lib/types';

  const total = $derived(
    ui.homes.reduce(
      (sum, home) => sum + home.devs.reduce((count, dev) => count + dev.nodes.length, 0),
      0,
    ),
  );

  const details = $derived.by(() => {
    const map = new Map<string, StateNode>();
    for (const device of ui.state?.payload?.devices ?? []) {
      for (const node of device.nodes) {
        map.set(`${device.dev_id}|${node.key}`, node);
      }
    }
    return map;
  });

  function poked(node: HTMLElement, tick: number) {
    let current = tick;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const reduced = window.matchMedia?.(
      '(prefers-reduced-motion: reduce)',
    ).matches;

    function flash() {
      if (reduced) return;
      node.classList.remove('poked');
      void node.offsetWidth;
      node.classList.add('poked');
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        node.classList.remove('poked');
        timer = null;
      }, 650);
    }

    return {
      update(next: number) {
        if (next === current) return;
        current = next;
        if (next) flash();
      },
      destroy() {
        if (timer) clearTimeout(timer);
        node.classList.remove('poked');
      },
    };
  }

  function bounds(detail: StateNode | null): string {
    if (!detail?.setpoint_bounds) return '—';
    const [low, high] = detail.setpoint_bounds;
    return `${Math.round(low)}–${Math.round(high)}${detail.units === 'F' ? '°F' : '°'}`;
  }
</script>

<aside class="rail scroll">
  {#if ui.homes.length === 0}
    <div class="waiting">
      <div class="skeleton" style="width: 62%"></div>
      <div class="skeleton" style="width: 84%"></div>
      <div class="skeleton" style="width: 71%"></div>
      <div class="skeleton" style="width: 48%"></div>
      <p class="hint">Waiting for the first snapshot…</p>
    </div>
  {:else}
    {#each ui.homes as home, homeIndex (homeIndex)}
      <div class="group">
        <div class="eyebrow">home</div>
        <div class="home">{home.name}</div>
      </div>

      {#each home.devs as dev (dev.dev_id)}
        <div class="device">
          <button
            class="devhead"
            class:active={ui.view === 'box' && ui.box === dev.dev_id}
            onclick={() => selectBox(dev.dev_id)}
            title={`${dev.name} · ${dev.dev_id}`}
            use:poked={ui.pokes[`${dev.dev_id}|`] ?? 0}
          >
            <span class="box" aria-hidden="true">
              <svg width="14" height="14" viewBox="0 0 14 14">
                <rect
                  x="1.2"
                  y="3"
                  width="11.6"
                  height="8"
                  rx="2"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.1"
                />
                <path d="M4.4 5.6v2.8M7 5.6v2.8M9.6 5.6v2.8" stroke="currentColor" stroke-width="1" />
              </svg>
            </span>
            <span class="devname">{dev.name}</span>
            <span class="devmeta mono" title="box power limit">
              {dev.powerLimit ? `${dev.powerLimit} W` : 'no limit'}{dev.away
                ? ' · away'
                : ''}
            </span>
            <span class="link" data-on={dev.connected} title={dev.connected ? 'box connected' : 'box offline'}></span>
          </button>

          {#each dev.nodes as node (node.key)}
            {@const health = nodeHealth(node, dev.connected)}
            {@const detail = details.get(`${dev.dev_id}|${node.key}`) ?? null}
            <button
              class="node"
              class:active={ui.view === 'node' &&
                ui.node?.dev_id === dev.dev_id &&
                ui.node?.key === node.key}
              onclick={() => selectNode(dev.dev_id, node.key)}
              title={`${node.type}/${node.addr} · ${healthLabel(health)}`}
              aria-label={`${node.name}, ${healthLabel(health)}`}
              use:poked={ui.pokes[`${dev.dev_id}|${node.key}`] ?? 0}
            >
              <span class="state" data-health={health}></span>
              <span class="nmain">
                <span class="ntop">
                  <span class="nname">{node.name}</span>
                  <span class="ntemp mono num">
                    {value('stemp', detail?.status?.stemp ?? node.status?.stemp)}
                  </span>
                </span>
                <span class="nmeta mono">
                  <span>{node.key}</span>
                  <span class="sep">·</span>
                  <span class="health">{healthLabel(health)}</span>
                  <span class="sep">·</span>
                  <span>{detail?.profile?.product_code ?? '—'}</span>
                  <span class="sep">·</span>
                  <span>{bounds(detail ?? null)}</span>
                  <span class="sep">·</span>
                  <span>r{detail?.revision ?? '—'}</span>
                  {#if detail?.deadline}
                    <span class="chip pending" data-tone="warn">
                      {detail.deadline.slot ?? detail.deadline.kind}
                    </span>
                  {/if}
                </span>
              </span>
            </button>
          {/each}
        </div>
      {/each}
    {/each}
  {/if}

  <div class="spacer"></div>

  <div class="hints mono">
    <div><kbd>j</kbd><kbd>k</kbd> move</div>
    <div><kbd>/</kbd> filter</div>
    <div><kbd>t</kbd> theme</div>
    <div class="muted">{total} nodes</div>
  </div>
</aside>

<style>
  .rail {
    background: var(--bg);
    padding: 10px 8px 8px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .group {
    padding: 6px 8px 4px;
  }

  .eyebrow {
    font-family: var(--mono);
    font-size: 9.5px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .home {
    font-size: 14px;
    font-weight: 560;
    letter-spacing: -0.01em;
    margin-top: 1px;
  }

  .device {
    padding: 2px 0 6px;
  }

  .devhead {
    position: relative;
    display: flex;
    align-items: center;
    gap: 7px;
    width: 100%;
    padding: 4px 8px;
    border-radius: 5px;
    color: var(--text-dim);
    text-align: left;
  }

  .devhead:hover {
    background: var(--bg-hover);
    color: var(--text);
  }

  .devhead.active {
    background: var(--bg-sel);
    color: var(--text);
  }

  .box {
    color: var(--text-faint);
    display: grid;
    place-items: center;
  }

  .devname {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 12px;
    color: var(--text-dim);
  }

  .devmeta {
    flex: none;
    font-size: 9px;
    color: var(--text-faint);
    white-space: nowrap;
  }

  .link {
    flex: none;
    margin-left: 2px;
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: var(--text-faint);
  }

  .link[data-on='true'] {
    background: var(--ok);
  }

  .node {
    display: grid;
    grid-template-columns: 10px minmax(0, 1fr);
    align-items: start;
    gap: 8px;
    width: 100%;
    min-height: 38px;
    padding: 5px 8px 5px 18px;
    border-radius: 5px;
    text-align: left;
    color: var(--text);
    position: relative;
  }

  .node:hover {
    background: var(--bg-hover);
  }

  .node.active {
    background: var(--bg-sel);
  }

  .devhead::after,
  .node::after {
    content: '';
    position: absolute;
    inset: 0;
    border-radius: inherit;
    pointer-events: none;
    opacity: 0;
    background: color-mix(in oklab, var(--in) 18%, transparent);
    box-shadow: inset 0 0 0 1px color-mix(in oklab, var(--in) 42%, transparent);
  }

  .devhead:global(.poked)::after,
  .node:global(.poked)::after {
    animation: rail-poke 620ms ease-out;
  }

  @keyframes rail-poke {
    0% {
      opacity: 0;
    }
    14% {
      opacity: 1;
    }
    100% {
      opacity: 0;
    }
  }

  .node.active::before {
    content: '';
    position: absolute;
    left: 7px;
    top: 7px;
    bottom: 7px;
    width: 2px;
    border-radius: 2px;
    background: var(--accent);
  }

  .state {
    margin-top: 5px;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--text-faint);
  }

  .state[data-health='heating'] {
    background: var(--out);
    box-shadow: 0 0 0 3px color-mix(in oklab, var(--out) 16%, transparent);
  }

  .state[data-health='idle'] {
    background: var(--in);
  }

  .state[data-health='lost'] {
    background: var(--err);
  }

  .nmain {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  .ntop {
    display: flex;
    align-items: baseline;
    gap: 8px;
    min-width: 0;
  }

  .nname {
    flex: 1;
    min-width: 0;
    font-size: 12.5px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .ntemp {
    flex: none;
    font-size: 11px;
    color: var(--text-dim);
  }

  .nmeta {
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
    overflow: hidden;
    font-size: 9px;
    color: var(--text-faint);
    white-space: nowrap;
  }

  .nmeta .sep {
    opacity: 0.55;
  }

  .nmeta .pending {
    height: 13px;
    margin-left: auto;
    padding: 0 3px;
    font-size: 8px;
  }

  .spacer {
    flex: 1;
  }

  .hints {
    display: grid;
    grid-template-columns: auto auto;
    gap: 4px 10px;
    padding: 10px 10px 4px;
    border-top: 1px solid var(--rule-soft);
    font-size: 10px;
    color: var(--text-faint);
  }

  .hints .muted {
    grid-column: 1 / -1;
    color: var(--text-faint);
    opacity: 0.75;
  }

  kbd {
    display: inline-block;
    min-width: 14px;
    padding: 0 3px;
    margin-right: 2px;
    border: 1px solid var(--rule-soft);
    border-radius: 3px;
    font-family: var(--mono);
    font-size: 9px;
    text-align: center;
    color: var(--text-dim);
  }

  .waiting {
    padding: 14px 10px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .skeleton {
    height: 9px;
    border-radius: 4px;
    background: var(--bg-raised);
    animation: pulse 1.6s ease-in-out infinite;
  }

  .hint {
    margin: 6px 0 0;
    font-size: 11px;
    color: var(--text-faint);
  }
</style>
