<script lang="ts">
  import { onMount } from 'svelte';
  import Header from './components/Header.svelte';
  import SessionBar from './components/SessionBar.svelte';
  import Rail from './components/Rail.svelte';
  import Stream from './components/Stream.svelte';
  import Inspector from './components/Inspector.svelte';
  import NodePanel from './components/NodePanel.svelte';
  import BoxPanel from './components/BoxPanel.svelte';
  import SessionDrawer from './components/SessionDrawer.svelte';
  import Login from './components/Login.svelte';
  import Footer from './components/Footer.svelte';
  import {
    bootstrap,
    closeDrawer,
    refreshSession,
    selectFrame,
    showStream,
    ui,
    visibleFrames,
  } from './lib/store.svelte';

  const MIN_INSPECTOR = 320;
  const MAX_INSPECTOR = 760;

  function maxInspector(): number {
    return Math.max(MIN_INSPECTOR, Math.min(MAX_INSPECTOR, window.innerWidth - 600));
  }

  function storedWidth(): number {
    try {
      const raw = Number(localStorage.getItem('sbx.inspectorW'));
      if (Number.isFinite(raw) && raw > 0) {
        return Math.max(MIN_INSPECTOR, Math.min(maxInspector(), raw));
      }
    } catch {
      // Storage can be unavailable; the default is fine.
    }
    return 400;
  }

  let inspectorWidth = $state(storedWidth());
  let resizing = $state(false);

  $effect(() => {
    try {
      localStorage.setItem('sbx.inspectorW', String(inspectorWidth));
    } catch {
      // Storage can be unavailable; the width still applies for this session.
    }
  });

  function startResize(event: PointerEvent): void {
    if (event.button !== 0) return;
    resizing = true;
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    event.preventDefault();
  }

  function moveResize(event: PointerEvent): void {
    if (!resizing) return;
    inspectorWidth = Math.max(
      MIN_INSPECTOR,
      Math.min(maxInspector(), window.innerWidth - event.clientX),
    );
  }

  function endResize(): void {
    resizing = false;
  }

  function nudgeResize(event: KeyboardEvent): void {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    const delta = event.key === 'ArrowLeft' ? 24 : -24;
    inspectorWidth = Math.max(
      MIN_INSPECTOR,
      Math.min(maxInspector(), inspectorWidth + delta),
    );
  }

  function clampResize(): void {
    inspectorWidth = Math.max(
      MIN_INSPECTOR,
      Math.min(maxInspector(), inspectorWidth),
    );
  }

  $effect(() => {
    document.documentElement.dataset.theme = ui.theme;
    try {
      localStorage.setItem('sbx.theme', ui.theme);
    } catch {
      // Storage can be unavailable; the theme still applies for this session.
    }
  });

  function isTyping(target: EventTarget | null): boolean {
    const element = target as HTMLElement | null;
    if (!element) return false;
    return (
      element.tagName === 'INPUT' ||
      element.tagName === 'TEXTAREA' ||
      element.tagName === 'SELECT' ||
      element.isContentEditable
    );
  }

  function move(delta: number): void {
    const list = visibleFrames();
    if (list.length === 0) return;
    const index = list.findIndex((frame) => frame.seq === ui.selected);
    const next =
      index === -1
        ? delta > 0
          ? list.length - 1
          : 0
        : Math.min(list.length - 1, Math.max(0, index + delta));
    const frame = list[next];
    if (!frame) return;
    selectFrame(frame.seq);
    requestAnimationFrame(() => {
      document
        .querySelector(`[data-seq="${frame.seq}"]`)
        ?.scrollIntoView({ block: 'nearest' });
    });
  }

  onMount(() => {
    void bootstrap();
    const sessionTimer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void refreshSession();
    }, 5000);
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (ui.drawer) {
        // The drawer owns focus and Escape while it is open.
        if (event.key === 'Escape') {
          event.preventDefault();
          closeDrawer();
        }
        return;
      }
      if (isTyping(event.target)) {
        if (event.key === 'Escape') (event.target as HTMLElement).blur();
        return;
      }
      switch (event.key) {
        case '/':
          event.preventDefault();
          showStream();
          ui.focusSearch += 1;
          break;
        case 'j':
          event.preventDefault();
          move(1);
          break;
        case 'k':
          event.preventDefault();
          move(-1);
          break;
        case 'Escape':
          selectFrame(null);
          showStream();
          break;
        case 't':
          ui.theme = ui.theme === 'instrument' ? 'desk' : 'instrument';
          break;
        default:
          break;
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.clearInterval(sessionTimer);
    };
  });
</script>

<svelte:window
  onpointermove={moveResize}
  onpointerup={endResize}
  onpointercancel={endResize}
  onresize={clampResize}
/>

{#if ui.booting}
  <div class="boot">connecting to the local session…</div>
{:else if !ui.authenticated}
  <Login />
{:else}
<div
  class="app"
  class:resizing
  style="--inspector-w: {inspectorWidth}px"
>
  <div class="chrome" inert={ui.drawer}>
    <Header />
    <SessionBar />
    <main class="main">
      <Rail />
      <section class="center">
        {#if ui.view === 'node' && ui.node}
          <NodePanel />
        {:else if ui.view === 'box' && ui.box}
          <BoxPanel />
        {:else}
          <Stream />
        {/if}
      </section>
      <div class="right">
        <button
          type="button"
          class="splitter"
          aria-label="Resize the detail pane"
          onpointerdown={startResize}
          onkeydown={nudgeResize}
        ></button>
        <Inspector />
      </div>
    </main>
    <Footer />
  </div>
  {#if ui.drawer}
    <SessionDrawer />
  {/if}
</div>
{/if}

<style>
  .app {
    height: 100%;
    /* A desktop tool: below this the columns would crush, so pan instead. */
    min-width: 1000px;
    display: grid;
    grid-template-rows:
      var(--header-h) var(--session-h) minmax(0, 1fr)
      var(--footer-h);
    background: var(--bg);
  }

  /* The drawer is a sibling so `inert` covers every other surface. */
  .chrome {
    display: contents;
  }

  .boot {
    display: grid;
    place-items: center;
    height: 100%;
    color: var(--text-faint);
    font-family: var(--mono);
    font-size: 11px;
  }

  .main {
    display: grid;
    grid-template-columns: var(--rail-w) minmax(0, 1fr) var(--inspector-w);
    min-height: 0;
  }

  .center {
    min-width: 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
    background: var(--bg-panel);
    border-left: 1px solid var(--rule-soft);
    border-right: 1px solid var(--rule-soft);
  }

  .right {
    position: relative;
    display: flex;
    min-width: 0;
    min-height: 0;
  }

  .right :global(.inspector) {
    flex: 1;
    min-width: 0;
  }

  .splitter {
    position: absolute;
    background: none;
    border: 0;
    padding: 0;
    left: -3px;
    top: 0;
    bottom: 0;
    width: 7px;
    z-index: 6;
    cursor: col-resize;
    touch-action: none;
    border-radius: 2px;
  }

  .splitter:hover,
  .splitter:focus-visible {
    background: color-mix(in oklab, var(--accent) 30%, transparent);
    outline: 2px solid var(--focus);
    outline-offset: -2px;
  }

  .app.resizing {
    cursor: col-resize;
    user-select: none;
  }

  @media (max-width: 1100px) {
    .main {
      grid-template-columns: 212px minmax(0, 1fr) var(--inspector-w);
    }
  }
</style>
