import { cleanup, fireEvent, render } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

import App from '../src/App.svelte';
import ControlRows from '../src/components/ControlRows.svelte';
import Login from '../src/components/Login.svelte';
import NodePanel from '../src/components/NodePanel.svelte';
import Rail from '../src/components/Rail.svelte';
import ScheduleEditor from '../src/components/ScheduleEditor.svelte';
import Stream from '../src/components/Stream.svelte';
import {
  ingest,
  openDrawer,
  reset,
  scheduleDrafts,
  selectFrame,
  selectNode,
  ui,
} from '../src/lib/store.svelte';
import type { NodeControl, NodeSchedule } from '../src/lib/types';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => jsonResponse({ ok: true })),
  );
  reset();
  ui.filters = { dir: 'all', q: '', kind: 'all' };
  ui.authenticated = true;
  ui.booting = false;
  ui.writeError = '';
  ui.writeBusy = '';
  ui.lastAccount = null;
  ui.follow = true;
});

afterEach(() => {
  cleanup();
  reset();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('Stream follow', () => {
  test('shared follow toggle updates the stream state', async () => {
    const { getByRole } = render(Stream);
    const checkbox = getByRole('checkbox') as HTMLInputElement;
    expect(checkbox.checked).toBe(true);
    await fireEvent.click(checkbox);
    expect(ui.follow).toBe(false);
  });
});

describe('Rail', () => {
  test('pokes the node row when a live frame lands and clears the class', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false })));
    ingest({
      type: 'frame',
      seq: 1,
      ts: '2026-12-07T00:00:00.000Z',
      dir: 'in',
      kind: 'snapshot',
      channel: 'ws',
      body: [
        {
          name: 'Home',
          devs: [
            {
              dev_id: 'd1',
              name: 'Box',
              devData: {
                connected: true,
                htr_system: { power_limit: 0 },
                nodes: [
                  {
                    type: 'htr',
                    addr: 0,
                    name: 'Living',
                    installed: true,
                    status: { stemp: '21.0', units: 'C' },
                    setup: { units: 'C' },
                  },
                ],
              },
            },
          ],
        },
      ],
    });

    const { container } = render(Rail);
    const row = container.querySelector<HTMLElement>('.node');
    expect(row).not.toBeNull();
    expect(row!.classList.contains('poked')).toBe(false);

    ui.pokes['d1|htr/0'] = 1;
    await tick();
    expect(row!.classList.contains('poked')).toBe(true);

    vi.advanceTimersByTime(700);
    expect(row!.classList.contains('poked')).toBe(false);
  });

  test('shows the live state setpoint over the stale login snapshot', () => {
    ingest({
      type: 'frame',
      seq: 1,
      ts: '2026-12-07T00:00:00.000Z',
      dir: 'in',
      kind: 'snapshot',
      channel: 'ws',
      body: [
        {
          name: 'Home',
          devs: [
            {
              dev_id: 'd1',
              name: 'Box',
              devData: {
                connected: true,
                away_status: { away: false },
                nodes: [
                  {
                    type: 'htr',
                    addr: 0,
                    name: 'Living',
                    installed: true,
                    status: { stemp: '19.0', units: 'C' },
                    setup: { units: 'C' },
                  },
                ],
              },
            },
          ],
        },
      ],
    });
    ui.state = {
      type: 'state',
      payload: {
        mode: 'live',
        power_limit_min: 1000,
        power_limit_max: 60000,
        uptime_s: 0,
        homes: [],
        devices: [
          {
            dev_id: 'd1',
            name: 'Hall Box',
            connected: true,
            away: true,
            power_limit: 0,
            box_power_limit_available: true,
            model_id: null,
            sw_version: null,
            serial_number: null,
            nodes: [
              {
                key: 'htr/0',
                type: 'htr',
                addr: '0',
                name: 'Living',
                available: true,
                revision: 2,
                units: 'C',
                target: 16,
                setpoint_bounds: [5, 30],
                status: { stemp: '16.0' },
                setup: {},
                prog: null,
                version: null,
                profile: null,
                boost: null,
                lock: null,
                controls: [],
                schedule: { kind: 'none', editable: false },
                deadline: null,
              },
            ],
          },
        ],
      },
    } as unknown as typeof ui.state;

    const { container } = render(Rail);
    expect(container.querySelector('.ntemp')?.textContent).toContain('16.0');
  });
});

describe('ControlRows', () => {
  test('wraps keyed number writes as { key, value } and keeps plain writes scalar', async () => {
    const onWrite = vi.fn();
    const controls: NodeControl[] = [
      {
        id: 'eco_temp',
        key: 'eco_temp',
        label: 'eco profile',
        kind: 'number',
        action: 'set_prog_temp',
        value: 18.0,
        group: 'schedule',
        min: 7.0,
        max: 28.0,
        step: 0.5,
        unit: '°',
      },
      {
        id: 'away_offset',
        label: 'away offset',
        kind: 'number',
        action: 'set_away_offset',
        value: 2.0,
        group: 'settings',
        min: 0.0,
        max: 5.0,
        step: 0.5,
        unit: '°',
      },
    ];

    const { getAllByRole } = render(ControlRows, {
      props: { controls, canWrite: true, onWrite },
    });
    const raiseButtons = getAllByRole('button', { name: /Raise/i });
    await fireEvent.click(raiseButtons[0]!);
    await fireEvent.click(raiseButtons[1]!);

    expect(onWrite).toHaveBeenNthCalledWith(1, 'set_prog_temp', {
      key: 'eco_temp',
      value: 18.5,
    });
    expect(onWrite).toHaveBeenNthCalledWith(2, 'set_away_offset', 2.5);
  });
});

describe('ScheduleEditor', () => {
  const emptySchedule: NodeSchedule = {
    kind: 'profiles',
    editable: true,
    profiles: ['frost', 'eco', 'comfort'],
    resolution: 0,
    slots: 24,
    week: {},
  };

  test('clicking a slot on an empty day builds a dense 24-slot array and survives remount', async () => {
    const first = render(ScheduleEditor, {
      props: {
        schedule: emptySchedule,
        devId: 'd1',
        nodeKey: 'htr/0',
        canWrite: true,
        controls: [],
      },
    });

    const cell = first.getByRole('button', { name: 'sun 10:00–11:00 frost' });
    await fireEvent.click(cell);
    // First click advances from frost (0) to eco (1).
    expect(
      first.getByRole('button', { name: 'sun 10:00–11:00 eco' }),
    ).toBeTruthy();

    // Unmounting persists the draft into scheduleDrafts so remounting restores it.
    first.unmount();
    const cached = scheduleDrafts.get('d1|htr/0|profiles:24');
    expect(cached?.profiles?.['0']).toHaveLength(24);
    expect(cached?.profiles?.['0']?.[10]).toBe(1);
    expect(cached?.profiles?.['0']?.[0]).toBe(0);

    const second = render(ScheduleEditor, {
      props: {
        schedule: emptySchedule,
        devId: 'd1',
        nodeKey: 'htr/0',
        canWrite: true,
        controls: [],
      },
    });
    expect(
      second.getByRole('button', { name: 'sun 10:00–11:00 eco' }),
    ).toBeTruthy();
  });

  test('a failed save after navigating away keeps the cached draft', async () => {
    selectNode('d1', 'htr/0');
    let resolveWrite!: (res: Response) => void;
    vi.stubGlobal(
      'fetch',
      vi.fn((input: string) =>
        input === '/api/write'
          ? new Promise<Response>((resolve) => {
              resolveWrite = resolve;
            })
          : Promise.resolve(jsonResponse({ type: 'state', payload: { devices: [] } })),
      ),
    );

    const view = render(ScheduleEditor, {
      props: {
        schedule: emptySchedule,
        devId: 'd1',
        nodeKey: 'htr/0',
        canWrite: true,
        controls: [],
      },
    });
    await fireEvent.click(view.getByRole('button', { name: 'sun 00:00–01:00 frost' }));
    const saveButton = view.getByRole('button', { name: /save/i });
    const clickDone = fireEvent.click(saveButton);

    // Navigate away (unmounting the editor) before the save fails.
    selectNode('d1', 'htr/1');
    view.unmount();
    resolveWrite(jsonResponse({ error: 'vendor rejected' }, 502));
    await clickDone;
    await Promise.resolve();
    await Promise.resolve();

    expect(scheduleDrafts.has('d1|htr/0|profiles:24')).toBe(true);
  });
  test('schedule controls explain why they are disabled', () => {
    const view = render(ScheduleEditor, {
      props: {
        schedule: emptySchedule,
        devId: 'd1',
        nodeKey: 'htr/0',
        canWrite: false,
        controls: [],
      },
    });
    expect(view.getByRole('status').textContent).toContain('Writes are off');
  });

  test('invalid thermostat input is rejected visibly instead of saving the old value', async () => {    const thermostat: NodeSchedule = {
      kind: 'thermostat',
      editable: true,
      thermostat: { '0': [{ m: 480, t: 20 }] },
    };
    const view = render(ScheduleEditor, {
      props: {
        schedule: thermostat,
        devId: 'd1',
        nodeKey: 'htr/0',
        canWrite: true,
        controls: [],
      },
    });
    const input = view.getByLabelText('sun segment end') as HTMLInputElement;
    await fireEvent.change(input, { target: { value: '25:00' } });
    expect(input.value).toBe('08:00');
    expect(view.getByRole('alert').textContent).toContain('00:00');
  });
});

describe('Login', () => {
  test('hydrates email and brand from ui.lastAccount on mount', async () => {
    ui.lastAccount = { api_name: 'api-haverland', username: 'user@example.test' };
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse([
          { key: 'api', name: 'Helki', url: 'https://helki.example/' },
          { key: 'api-haverland', name: 'Haverland', url: 'https://haverland.example/' },
        ]),
      ),
    );

    const { getByLabelText } = render(Login);
    const email = getByLabelText(/email/i) as HTMLInputElement;
    expect(email.value).toBe('user@example.test');
  });
});

describe('Stream', () => {
  test('keeps a visible row tabbable when the selected frame is filtered out', async () => {
    ingest({
      type: 'frame',
      seq: 1,
      ts: '2026-12-07T00:00:01.000Z',
      dir: 'out',
      kind: 'exchange',
      channel: 'rest',
      body: { method: 'get_nodes', path: 'devs/d1/mgr/nodes', ms: 3 },
    });
    ingest({
      type: 'frame',
      seq: 2,
      ts: '2026-12-07T00:00:02.000Z',
      dir: 'out',
      kind: 'exchange',
      channel: 'rest',
      body: { method: 'set_power_limit', path: 'devs/d1/htr_system/power_limit', ms: 5 },
    });
    selectFrame(1);
    ui.filters.dir = 'write';

    const { container } = render(Stream);
    const rows = Array.from(container.querySelectorAll<HTMLButtonElement>('button.row'));
    expect(rows).toHaveLength(1);
    expect(rows[0]?.getAttribute('data-seq')).toBe('2');
    expect(rows[0]?.getAttribute('tabindex')).toBe('0');
  });

  test('keeps a long exchange error inside the result column', () => {
    ingest({
      type: 'frame',
      seq: 3,
      ts: '2026-12-07T00:00:03.000Z',
      dir: 'out',
      kind: 'exchange',
      channel: 'rest',
      body: {
        method: 'get_power_limit',
        path: 'devs/016312604b674d8450/htr_system/power_limit',
        error:
          'SmartboxError: smartbox API rejected GET devs/016312604b674d8450/htr_system/power_limit (status=404)',
        ms: 34,
      },
    });

    const { container } = render(Stream);
    const result = container.querySelector<HTMLElement>('.ms');
    expect(result?.textContent?.trim()).toBe('404 · 34 ms');
    expect(result?.getAttribute('title')).toContain('(status=404)');
  });
});

describe('NodePanel base mode', () => {
  test('names the stored mode and puts boost first while it runs', () => {
    ui.writesEnabled = true;
    ui.view = 'node';
    ui.node = { dev_id: 'd1', key: 'htr/2' };
    ui.homes = [
      {
        name: 'Home',
        devs: [
          {
            dev_id: 'd1',
            name: 'Box',
            connected: true,
            away: false,
            powerLimit: 0,
            nodes: [
              {
                key: 'htr/2',
                type: 'htr',
                addr: '2',
                name: 'Heater',
                installed: true,
                lost: false,
                status: { mode: 'off', boost: true, active: true },
                setup: {},
                prog: null,
                version: null,
              },
            ],
          },
        ],
      },
    ];
    ui.state = {
      type: 'state',
      payload: {
        mode: 'live',
        power_limit_min: 1000,
        power_limit_max: 60000,
        uptime_s: 1,
        devices: [
          {
            dev_id: 'd1',
            name: 'Box',
            connected: true,
            away: false,
            power_limit: 0,
            box_power_limit_available: false,
            model_id: '0132',
            sw_version: '1.8.0',
            serial_number: '10',
            nodes: [
              {
                key: 'htr/2',
                type: 'htr',
                addr: '2',
                name: 'Heater',
                available: true,
                revision: 1,
                units: 'C',
                target: 20,
                setpoint_bounds: [5, 30],
                status: {
                  mode: 'off',
                  boost: true,
                  active: true,
                  stemp: '20.0',
                  mtemp: '19.0',
                },
                setup: {},
                prog: null,
                version: null,
                profile: null,
                boost: { available: true, path: 'legacy', active: true },
                lock: null,
                controls: [
                  {
                    id: 'mode',
                    label: 'mode',
                    kind: 'select',
                    action: 'set_mode',
                    value: 'off',
                    group: 'control',
                    options: [
                      { label: 'off', value: 'off' },
                      { label: 'auto', value: 'auto' },
                    ],
                  },
                ],
                schedule: { kind: 'none', editable: false },
                deadline: null,
              },
            ],
          },
        ],
      },
    } as unknown as typeof ui.state;

    const { getByRole, getByText } = render(NodePanel);

    expect(getByRole('group', { name: 'Base mode' })).toBeTruthy();
    expect(getByText('base mode')).toBeTruthy();
    expect(getByText('base off')).toBeTruthy();
  });
});

describe('App modal drawer', () => {
  test('blocks global shortcuts while open and closes on Escape', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) => {
        if (input === '/api/health') {
          return jsonResponse({ authenticated: true, writes_enabled: false });
        }
        return jsonResponse({ type: 'state', payload: { devices: [] } });
      }),
    );
    class DummyWebSocket {
      onopen: (() => void) | null = null;
      onmessage: ((e: MessageEvent<string>) => void) | null = null;
      onclose: (() => void) | null = null;
      onerror: (() => void) | null = null;
      close(): void {}
    }
    vi.stubGlobal('WebSocket', DummyWebSocket);

    render(App);
    openDrawer();
    const themeBefore = ui.theme;
    const focusBefore = ui.focusSearch;

    await fireEvent.keyDown(window, { key: 't' });
    await fireEvent.keyDown(window, { key: '/' });
    expect(ui.theme).toBe(themeBefore);
    expect(ui.focusSearch).toBe(focusBefore);
    expect(ui.drawer).toBe(true);

    await fireEvent.keyDown(window, { key: 'Escape' });
    expect(ui.drawer).toBe(false);
  });
});
