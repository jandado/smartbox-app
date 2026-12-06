<script lang="ts">
  let { checked = $bindable(true) }: { checked?: boolean } = $props();
</script>

<label class="follow" title="Scroll with new frames">
  <input type="checkbox" bind:checked />
  <span class="box" aria-hidden="true"></span>
  <span class="txt">follow</span>
</label>

<style>
  .follow {
    display: flex;
    align-items: center;
    gap: 5px;
    font-family: var(--mono);
    font-size: 10px;
    color: var(--text-faint);
    cursor: pointer;
    user-select: none;
  }

  .follow input {
    position: absolute;
    opacity: 0;
    width: 0;
    height: 0;
  }

  .follow .box {
    width: 11px;
    height: 11px;
    border: 1px solid var(--rule);
    border-radius: 3px;
    display: grid;
    place-items: center;
  }

  .follow input:checked + .box {
    background: var(--accent);
    border-color: var(--accent);
  }

  .follow input:checked + .box::after {
    content: '';
    width: 5px;
    height: 3px;
    border-left: 1.4px solid var(--bg);
    border-bottom: 1.4px solid var(--bg);
    transform: rotate(-45deg) translateY(-1px);
  }

  .follow:has(input:focus-visible) .box {
    outline: 2px solid var(--focus);
    outline-offset: 1px;
  }
</style>
