<script lang="ts">
  import JsonTree from './JsonTree.svelte';
  import { untrack } from 'svelte';

  interface Props {
    value: unknown;
    name?: string;
    depth?: number;
  }

  let { value, name = '', depth = 0 }: Props = $props();
  // Deep nodes start collapsed; the depth is an initial value by design.
  let open = $state(untrack(() => depth) < 1);

  const isArray = $derived(Array.isArray(value));
  const isObject = $derived(value !== null && typeof value === 'object');
  const entries: [string, unknown][] = $derived(
    isObject ? Object.entries(value as Record<string, unknown>) : [],
  );

  const kind = $derived(
    value === null
      ? 'null'
      : typeof value === 'string'
        ? 'string'
        : typeof value === 'number'
          ? 'number'
          : typeof value === 'boolean'
            ? 'boolean'
            : isArray
              ? 'array'
              : 'object',
  );

  const display = $derived(
    kind === 'string' ? `"${String(value)}"` : kind === 'null' ? 'null' : String(value),
  );
</script>

{#if !isObject}
  <div class="leaf">
    {#if name}<span class="key">{name}</span><span class="punct">:</span>{/if}
    <span class="val" data-kind={kind}>{display}</span>
  </div>
{:else}
  <div class="node">
    <button class="toggle" aria-expanded={open} onclick={() => (open = !open)}>
      <span class="caret" data-open={open} aria-hidden="true">▸</span>
      {#if name}<span class="key">{name}</span><span class="punct">:</span>{/if}
      <span class="count">{isArray ? `[${entries.length}]` : `{${entries.length}}`}</span>
    </button>
    {#if open}
      <div class="children">
        {#each entries as [key, item] (key)}
          <JsonTree value={item} name={key} depth={depth + 1} />
        {/each}
      </div>
    {/if}
  </div>
{/if}

<style>
  .leaf,
  .toggle {
    display: flex;
    align-items: baseline;
    gap: 2px;
    min-height: 19px;
    padding-left: 14px;
    font-family: var(--mono);
    font-size: 11.5px;
    line-height: 19px;
    white-space: pre-wrap;
    word-break: break-word;
  }

  .toggle {
    padding-left: 0;
    text-align: left;
    width: 100%;
    border-radius: 3px;
  }

  .toggle:hover {
    background: var(--bg-hover);
  }

  .caret {
    width: 14px;
    flex: none;
    color: var(--text-faint);
    font-size: 8px;
    transition: transform 120ms ease;
    display: inline-block;
    text-align: center;
  }

  .caret[data-open='true'] {
    transform: rotate(90deg);
  }

  .key {
    color: var(--text-dim);
  }

  .punct {
    color: var(--text-faint);
    margin-right: 4px;
  }

  .count {
    color: var(--text-faint);
    font-size: 10.5px;
  }

  .val[data-kind='string'] {
    color: var(--json-str);
  }

  .val[data-kind='number'] {
    color: var(--json-num);
  }

  .val[data-kind='boolean'] {
    color: var(--json-bool);
  }

  .val[data-kind='null'] {
    color: var(--text-faint);
    font-style: italic;
  }

  .children {
    margin-left: 7px;
    border-left: 1px solid var(--rule-soft);
    padding-left: 7px;
  }
</style>
