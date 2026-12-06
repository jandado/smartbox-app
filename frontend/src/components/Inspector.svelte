<script lang="ts">
  import { deviceOf, nodeTitle, selectFrame, ui } from '../lib/store.svelte';
  import { clock, value } from '../lib/format';
  import { channel, exchangeOf, httpVerb } from '../lib/wire';
  import JsonTree from './JsonTree.svelte';
  import type { Frame } from '../lib/types';

  const frame = $derived(ui.frames.find((item) => item.seq === ui.selected) ?? null);
  const chips = $derived(frame ? channel(frame) : null);
  const device = $derived(frame ? deviceOf(frame.dev_id) : null);
  const node = $derived(frame ? nodeTitle(frame.dev_id, frame.nodeKey) : '');
  const targetLabel = $derived(
    device ? (node ? `${device.name} · ${node}` : device.name) : node || 'the box',
  );
  const gap = $derived.by(() => {
    if (!frame) return null;
    const index = ui.frames.findIndex((item) => item.seq === frame.seq);
    const previous = index > 0 ? ui.frames[index - 1] : null;
    if (!previous) return null;
    return new Date(frame.ts).getTime() - new Date(previous.ts).getTime();
  });

  const changes = $derived(frame?.changes ?? []);
  /** A REST call and its reply are one record. */
  const exchange = $derived(frame ? exchangeOf(frame) : null);

  let tab = $state<'raw' | 'meaning' | 'timing'>('raw');
  let copied = $state(false);
  let copyError = $state('');

  async function copy(): Promise<void> {
    if (!frame) return;
    copyError = '';
    try {
      const raw = frame.raw;
      const text =
        typeof raw === 'string'
          ? (() => {
              try {
                return JSON.stringify(JSON.parse(raw), null, 2);
              } catch {
                return raw;
              }
            })()
          : JSON.stringify(raw ?? frame.body, null, 2);
      await navigator.clipboard.writeText(text);
      copied = true;
      setTimeout(() => (copied = false), 1200);
    } catch {
      copied = false;
      copyError = 'Copy failed — select the text to copy manually.';
    }
  }

  function rawValue(frame: Frame): unknown {
    const raw = frame.raw;
    if (typeof raw === 'string') {
      try {
        return JSON.parse(raw);
      } catch {
        return raw;
      }
    }
    return raw ?? frame.body;
  }

  function fmtGap(ms: number | null): string {
    if (ms === null) return '—';
    if (ms < 1) return '<1 ms';
    if (ms < 1000) return `${Math.round(ms)} ms`;
    return `${(ms / 1000).toFixed(2)} s`;
  }
</script>

<aside class="inspector">
  {#if !frame}
    <div class="blank">
      <div class="dashed">
        <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
          <path
            d="M3 5.5h6l1.6 2H19v9.5H3z"
            fill="none"
            stroke="currentColor"
            stroke-width="1.2"
            stroke-linejoin="round"
          />
          <path d="M7 12h8M7 14.6h5" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity="0.6" />
        </svg>
        <p class="t">Select a frame</p>
        <p class="s">Its raw shape, its meaning and its timing land here.</p>
      </div>
      <div class="keys mono">
        <span><kbd>j</kbd><kbd>k</kbd> move</span>
        <span><kbd>/</kbd> filter</span>
        <span><kbd>esc</kbd> clear</span>
      </div>
    </div>
  {:else}
    <header class="ihead">
      <div class="line1">
        <span class="glyph" data-dir={frame.dir} aria-hidden="true">
          {frame.dir === 'in' ? '▸' : '◂'}
        </span>
        <span class="path mono">{frame.path ?? frame.kind}</span>
        <button class="close" onclick={() => selectFrame(null)} aria-label="Clear selection">
          ×
        </button>
      </div>
      <div class="line2 mono">
        <span>#{frame.seq}</span>
        <span class="dim">·</span>
        <span>{clock(frame.ts)}</span>
        <span class="dim">·</span>
        <span>{device?.name ?? 'unknown box'}{node ? ` · ${node}` : ''}</span>
      </div>
      <div class="chips">
        {#if chips}<span class="chip" data-tone={chips.tone}>{chips.label}</span>{/if}
        <span class="chip">{frame.dir}</span>
        {#if frame.action}<span class="chip">{frame.action}</span>{/if}
      </div>
    </header>

    <div class="tabs" role="tablist" aria-label="Inspector">
      <button role="tab" aria-selected={tab === 'raw'} class:active={tab === 'raw'} onclick={() => (tab = 'raw')}>Raw</button>
      <button role="tab" aria-selected={tab === 'meaning'} class:active={tab === 'meaning'} onclick={() => (tab = 'meaning')}>
        Meaning
        {#if changes.length > 0}
          <span class="badge">{changes.length}</span>
        {/if}
      </button>
      <button role="tab" aria-selected={tab === 'timing'} class:active={tab === 'timing'} onclick={() => (tab = 'timing')}>Timing</button>
      <button class="copy" onclick={copy}>{copied ? 'copied' : copyError ? 'copy failed' : 'copy'}</button>
    </div>
    {#if copyError}
      <p class="note err" role="alert">{copyError}</p>
    {/if}

    <div class="body scroll" role="tabpanel">
      {#if tab === 'raw'}
        {#if exchange}
          <div class="exchange">
            <div class="part">
              <div class="parthead mono">
                <span>request</span>
                <span class="pmeta">{httpVerb(exchange.method)} {exchange.path ?? ''}</span>
              </div>
              {#if exchange.request === undefined || exchange.request === null}
                <p class="note">No request arguments.</p>
              {:else}
                <JsonTree value={exchange.request} />
              {/if}
            </div>
            <div class="part">
              <div class="parthead mono">
                <span>response</span>
                <span class="pmeta" class:err={exchange.error}>
                  {exchange.error ?? 'ok'} · {exchange.ms} ms
                </span>
              </div>
              {#if exchange.error}
                <p class="note err">{exchange.error}</p>
              {:else if exchange.response === undefined || exchange.response === null}
                <p class="note">The server returned no body.</p>
              {:else}
                <JsonTree value={exchange.response} />
              {/if}
            </div>
          </div>
        {:else}
          <div class="json">
            <JsonTree value={rawValue(frame)} />
          </div>
        {/if}
      {:else if tab === 'meaning'}
        {#if exchange}
          <p class="intent">
            {httpVerb(exchange.method)} {exchange.path ?? ''}
            {#if exchange.error}
              failed with {exchange.error}
            {:else}
              returned in {exchange.ms} ms
            {/if}
          </p>
          <p class="note">
            One REST call. Its request arguments and response body are bundled
            in this record.
          </p>
        {:else if changes.length > 0}
          <div class="changes">
            {#each changes as change, index (change.key + String(change.text ?? '') + index)}
              <div class="change">
                <span class="ckey mono">{change.key}</span>
                <span class="cvals mono">
                  {#if change.text}
                    <span class="to">{change.text}</span>
                  {:else}
                    <span class="from">{value(change.key, change.from)}</span>
                    <span class="arrow">→</span>
                    <span class="to">{value(change.key, change.to)}</span>
                  {/if}
                </span>
              </div>
            {/each}
          </div>
        {:else}
          <p class="note">
            {#if frame.kind === 'snapshot'}
              This snapshot replaced the device tree.
            {:else}
              This frame carries no change the app could map onto a device.
            {/if}
          </p>
        {/if}
      {:else}
        <dl class="facts">
          {#if exchange}
            <dt>method</dt><dd class="mono">{httpVerb(exchange.method)}</dd>
            <dt>path</dt><dd class="mono">{exchange.path ?? '—'}</dd>
            <dt>elapsed</dt><dd class="mono">{exchange.ms} ms</dd>
            {#if exchange.error}<dt>error</dt><dd class="mono">{exchange.error}</dd>{/if}
          {/if}
          <dt>channel</dt>
          <dd class="mono">{frame.channel ?? 'ws'}</dd>
          <dt>kind</dt>
          <dd class="mono">{frame.kind}</dd>
          <dt>slot</dt>
          <dd class="mono">{frame.slot}</dd>
          <dt>since previous</dt>
          <dd class="mono">{fmtGap(gap)}</dd>
        </dl>
      {/if}
    </div>
  {/if}
</aside>

<style>
  .inspector {
    display: grid;
    grid-template-rows: auto auto minmax(0, 1fr);
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: var(--bg);
    border-left: 1px solid var(--rule-soft);
  }

  .blank {
    grid-row: 1 / -1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 18px;
    padding: 24px;
    color: var(--text-faint);
  }

  .dashed {
    display: grid;
    justify-items: center;
    gap: 6px;
    padding: 26px 22px;
    border: 1px dashed var(--rule);
    border-radius: var(--radius-lg);
    text-align: center;
    max-width: 260px;
    color: var(--text-faint);
  }

  .dashed .t {
    margin: 4px 0 0;
    font-size: 12.5px;
    color: var(--text-dim);
  }

  .dashed .s {
    margin: 0;
    font-size: 11px;
    line-height: 1.5;
  }

  .keys {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 12px;
    font-size: 10px;
  }

  kbd {
    display: inline-block;
    min-width: 14px;
    padding: 0 3px;
    margin-right: 2px;
    border: 1px solid var(--rule-soft);
    border-radius: 3px;
    font-size: 9px;
    text-align: center;
    color: var(--text-dim);
  }

  .ihead {
    min-width: 0;
    padding: 10px 12px 8px;
    border-bottom: 1px solid var(--rule-soft);
  }

  .line1 {
    display: flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
  }

  .glyph {
    font-size: 10px;
  }

  .glyph[data-dir='in'] {
    color: var(--in);
  }

  .glyph[data-dir='out'] {
    color: var(--out);
  }

  .path {
    flex: 1;
    min-width: 0;
    font-size: 11.5px;
    color: var(--text);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .close {
    width: 20px;
    height: 20px;
    border-radius: 4px;
    color: var(--text-faint);
    font-size: 15px;
    line-height: 1;
  }

  .close:hover {
    background: var(--bg-hover);
    color: var(--text);
  }

  .line2 {
    display: flex;
    min-width: 0;
    gap: 5px;
    margin-top: 3px;
    font-size: 10px;
    color: var(--text-faint);
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }

  .dim {
    opacity: 0.6;
  }

  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-top: 8px;
  }

  .tabs {
    display: flex;
    align-items: center;
    gap: 2px;
    min-width: 0;
    padding: 6px 8px;
    border-bottom: 1px solid var(--rule-soft);
  }

  .tabs button {
    height: 22px;
    padding: 0 8px;
    border-radius: 4px;
    font-size: 11.5px;
    color: var(--text-faint);
  }

  .tabs button:hover {
    color: var(--text);
    background: var(--bg-hover);
  }

  .tabs button.active {
    color: var(--text);
    background: var(--bg-raised);
    box-shadow: inset 0 0 0 1px var(--rule-soft);
  }

  .badge {
    margin-left: 4px;
    padding: 0 4px;
    border-radius: 999px;
    background: color-mix(in oklab, var(--accent) 22%, transparent);
    color: var(--accent);
    font-family: var(--mono);
    font-size: 9px;
  }

  .tabs .copy {
    margin-left: auto;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-faint);
  }

  .body {
    min-width: 0;
    min-height: 0;
    padding: 8px 10px 14px;
  }

  .json {
    padding: 2px 0;
  }

  .exchange {
    display: flex;
    flex-direction: column;
  }

  .part + .part {
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid var(--rule-soft);
  }

  .parthead {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px;
    padding: 2px 0 4px;
    font-size: 9px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  .pmeta {
    text-transform: none;
    letter-spacing: 0;
    color: var(--text-dim);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .pmeta.err {
    color: var(--warn);
  }

  .changes {
    display: flex;
    flex-direction: column;
  }

  .change {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding: 5px 4px;
    border-bottom: 1px solid var(--rule-soft);
  }

  .ckey {
    min-width: 92px;
    font-size: 11px;
    color: var(--text-dim);
  }

  .cvals {
    display: flex;
    align-items: baseline;
    gap: 6px;
    font-size: 11.5px;
    flex-wrap: wrap;
  }

  .from {
    color: var(--text-faint);
    text-decoration: line-through;
    text-decoration-color: var(--rule);
  }

  .arrow {
    color: var(--text-faint);
    font-size: 10px;
  }

  .to {
    color: var(--text);
  }

  .intent {
    margin: 2px 2px 10px;
    padding: 10px 12px;
    border: 1px solid var(--rule-soft);
    border-radius: var(--radius);
    background: var(--bg-panel);
    font-size: 12px;
    line-height: 1.5;
    color: var(--text);
  }

  .note {
    margin: 4px 2px;
    padding: 12px;
    border: 1px dashed var(--rule-soft);
    border-radius: var(--radius);
    font-size: 11.5px;
    line-height: 1.55;
    color: var(--text-faint);
  }

  .facts {
    display: grid;
    grid-template-columns: 108px 1fr;
    gap: 6px 10px;
    margin: 4px 2px;
    font-size: 11.5px;
  }

  .facts dt {
    color: var(--text-faint);
  }

  .facts dd {
    margin: 0;
    color: var(--text-dim);
    word-break: break-word;
  }
</style>
