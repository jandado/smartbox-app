<script lang="ts">
  import { onMount } from 'svelte';
  import { login, ui } from '../lib/store.svelte';

  interface ResellerRow {
    key: string;
    name: string;
    url: string;
  }

  let apiName = $state(ui.lastAccount?.api_name ?? 'api');
  let username = $state(ui.lastAccount?.username ?? '');
  let password = $state('');
  let resellers = $state<ResellerRow[]>([]);
  let resellerError = $state('');

  async function loadResellers(): Promise<void> {
    resellerError = '';
    try {
      const response = await fetch('/api/resellers');
      if (!response.ok) throw new Error(String(response.status));
      resellers = (await response.json()) as ResellerRow[];
    } catch {
      resellerError = 'Could not load the brand list.';
    }
  }

  onMount(loadResellers);

  async function submit(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    await login(apiName, username, password);
  }
</script>

<div class="gate">
  <div class="card">
    <div class="brand">
      <span class="mark" aria-hidden="true">
        <svg width="22" height="22" viewBox="0 0 20 20">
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
      <span class="chip">live</span>
    </div>

    <h1>Connect your account</h1>
    <p class="lede">
      Sign in with the same account you use in your heater brand's app. The
      session watches the wire; writes stay off until you arm them.
    </p>

    <form onsubmit={submit}>
      <label>
        <span class="label">brand</span>
        <select bind:value={apiName} disabled={ui.loginBusy}>
          {#each resellers as row (row.key)}
            <option value={row.key}>{row.name}</option>
          {/each}
          {#if resellers.length === 0}
            <option value="api">Helki</option>
          {/if}
        </select>
        {#if resellerError}
          <span class="error" role="alert">
            {resellerError}
            <button type="button" class="linkish" onclick={loadResellers}>retry</button>
          </span>
        {/if}
      </label>

      <label>
        <span class="label">email</span>
        <input
          bind:value={username}
          type="email"
          autocomplete="username"
          spellcheck="false"
          required
          disabled={ui.loginBusy}
        />
      </label>

      <label>
        <span class="label">password</span>
        <input
          bind:value={password}
          type="password"
          autocomplete="current-password"
          required
          disabled={ui.loginBusy}
        />
      </label>

      {#if ui.loginError}
        <p class="error" role="alert">{ui.loginError}</p>
      {/if}

      <button class="submit" type="submit" disabled={ui.loginBusy}>
        {ui.loginBusy ? 'connecting…' : 'connect'}
      </button>
    </form>

    <p class="fine">
      The password goes to the vendor's API from this machine and is not stored.
      Only a refresh token is cached, owner-only. Pick the brand your account
      was created with — the same password fails under another one.
    </p>
  </div>
</div>

<style>
  .gate {
    display: grid;
    place-items: center;
    height: 100%;
    padding: 24px;
    background: var(--bg);
  }

  .card {
    width: 392px;
    max-width: 100%;
    padding: 26px 26px 22px;
    border: 1px solid var(--rule);
    border-radius: 12px;
    background: var(--bg-panel);
    box-shadow: var(--shadow);
  }

  .brand {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--accent);
    margin-bottom: 18px;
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
  }

  .brand .chip {
    margin-left: auto;
  }

  h1 {
    margin: 0 0 6px;
    font-size: 20px;
    font-weight: 540;
    letter-spacing: -0.015em;
  }

  .lede {
    margin: 0 0 18px;
    font-size: 12px;
    line-height: 1.55;
    color: var(--text-dim);
  }

  form {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  label {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .label {
    font-family: var(--mono);
    font-size: 9px;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--text-faint);
  }

  input,
  select {
    height: 32px;
    padding: 0 9px;
    border: 1px solid var(--rule);
    border-radius: 6px;
    background: var(--bg);
    color: var(--text);
    font: inherit;
    font-size: 12.5px;
  }

  input:focus-visible,
  select:focus-visible {
    border-color: var(--focus);
    outline: 2px solid var(--focus);
    outline-offset: 1px;
  }

  .error {
    margin: 0;
    padding: 7px 9px;
    border: 1px solid color-mix(in oklab, var(--err) 40%, transparent);
    border-radius: 6px;
    background: color-mix(in oklab, var(--err) 10%, transparent);
    color: var(--err);
    font-size: 11.5px;
    line-height: 1.45;
  }

  .linkish {
    margin-left: 6px;
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
  }

  .submit {
    height: 34px;
    margin-top: 2px;
    border-radius: 6px;
    background: var(--accent);
    color: #12100c;
    font-size: 12.5px;
    font-weight: 560;
  }

  .submit:hover {
    filter: brightness(1.06);
  }

  .submit:disabled {
    opacity: 0.7;
    cursor: default;
  }
  .fine {
    margin: 16px 0 0;
    font-size: 10.5px;
    line-height: 1.55;
    color: var(--text-faint);
  }
</style>
