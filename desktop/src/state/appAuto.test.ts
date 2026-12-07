import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AppAutoEvent } from '../bridge';
import type { MockBridge } from '../bridge/mock-types';
import { installBridge, resetApp } from '../test/harness';
import { useAccounts } from './accounts';
import { useAppAuto } from './appAuto';
import { applyDefaultProxy } from './commands';
import { useUi } from './ui';
import { connect } from './wiring';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const EXIT: AppAutoEvent = { event: 'exit', code: 1 };
const STOPPED = { message: 'Antigravity 自动换号意外停止了，稍后会自动重试', tone: 'error' };
const toasts = () =>
  useUi.getState().toasts.map((toast) => ({ message: toast.message, tone: toast.tone }));
const appAuto = () => useAppAuto.getState();

let disconnect: (() => void) | undefined;

/** The app as it opens: the backend connected, then the accounts read. */
async function open(group?: string): Promise<MockBridge> {
  const bridge = installBridge();
  if (group !== undefined) await bridge.setAppAutoGroup(group);
  disconnect = connect(bridge);
  await useAccounts.getState().load();
  return bridge;
}

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  disconnect?.();
  disconnect = undefined;
  vi.useRealTimers();
});

describe('the task that switches the Antigravity app', () => {
  it('starts as soon as the accounts say a group is chosen', async () => {
    const bridge = installBridge();
    await bridge.setAppAutoGroup('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto');
    disconnect = connect(bridge);

    await useAccounts.getState().load();

    expect(start).toHaveBeenCalledOnce();
    expect(bridge.controls.appAutoRunning()).toBe(true);
  });

  it('does not start without a group', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startAppAuto');
    disconnect = connect(bridge);

    await useAccounts.getState().load();
    appAuto().sync();

    expect(start).not.toHaveBeenCalled();
  });

  it('is not started a second time while it runs', async () => {
    const bridge = await open('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto');

    appAuto().sync();
    appAuto().sync();

    expect(start).not.toHaveBeenCalled();
    expect(appAuto().running).toBe(true);
  });

  it('starts when a group is chosen, and stops for good when it is cleared', async () => {
    const bridge = await open();
    const start = vi.spyOn(bridge, 'startAppAuto');

    await expect(appAuto().setGroup('pro')).resolves.toBe(true);
    expect(useAccounts.getState().snapshot?.app_auto_group).toBe('Pro');
    expect(start).toHaveBeenCalledOnce();

    await expect(appAuto().setGroup('')).resolves.toBe(true);
    expect(useAccounts.getState().snapshot?.app_auto_group).toBeUndefined();
    expect(bridge.controls.appAutoRunning()).toBe(false);
    await vi.advanceTimersByTimeAsync(10);
    await vi.advanceTimersByTimeAsync(3_600_000);

    expect(start).toHaveBeenCalledOnce();
    expect(appAuto().running).toBe(false);
    expect(toasts()).toEqual([]);
  });

  it('stops when the group is gone from the accounts, as when its last account left', async () => {
    const bridge = await open('Pro');
    expect(bridge.controls.appAutoRunning()).toBe(true);

    await bridge.setRotationGroup('alice@gmail.com', '');
    await bridge.setRotationGroup('bob.work@gmail.com', '');
    await bridge.setRotationGroup('dave@gmail.com', '');
    await useAccounts.getState().reload();

    expect(useAccounts.getState().snapshot?.app_auto_group).toBeUndefined();
    expect(bridge.controls.appAutoRunning()).toBe(false);
  });

  it('shows why a group was refused, and changes nothing', async () => {
    const bridge = await open();
    const start = vi.spyOn(bridge, 'startAppAuto');

    await expect(appAuto().setGroup('Nope')).resolves.toBe(false);

    expect(toasts()).toEqual([{ message: '没有名为「Nope」的分组', tone: 'error' }]);
    expect(useAccounts.getState().snapshot?.app_auto_group).toBeUndefined();
    expect(appAuto().saving).toBe(false);
    expect(start).not.toHaveBeenCalled();
  });

  it('tells the user the app was moved, and reads the accounts again to show it', async () => {
    const bridge = await open('Pro');
    const reads = vi.spyOn(bridge, 'accounts');
    const message = 'Antigravity 的额度快用完了，已自动换到 alice@gmail.com';

    bridge.controls.emitAppAuto({ event: 'switched', message, email: 'alice@gmail.com' });

    expect(toasts()).toEqual([{ message, tone: 'success' }]);
    expect(reads).toHaveBeenCalledOnce();
  });

  it('tells the user when the app should have been moved and could not be', async () => {
    const bridge = await open('Pro');
    const message = 'Antigravity 当前账号的额度快用完了，分组「Pro」里没有额度充足的其它账号';

    bridge.controls.emitAppAuto({ event: 'stuck', message, email: '' });

    expect(toasts()).toEqual([{ message, tone: 'error' }]);
  });

  it('starts again after it ends by itself, waiting twice as long while it keeps failing', async () => {
    const bridge = await open('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto');

    bridge.controls.emitAppAuto(EXIT);
    await vi.advanceTimersByTimeAsync(29_999);
    expect(start).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(start).toHaveBeenCalledTimes(1);

    bridge.controls.emitAppAuto(EXIT);
    await vi.advanceTimersByTimeAsync(59_999);
    expect(start).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(start).toHaveBeenCalledTimes(2);
  });

  it('tells the user when it ends by itself, but only the first time of a streak of failures', async () => {
    const bridge = await open('Pro');

    bridge.controls.emitAppAuto(EXIT);
    expect(toasts()).toEqual([STOPPED]);

    // Long enough for that notice to have gone, and the task to have started again.
    await vi.advanceTimersByTimeAsync(30_000);
    bridge.controls.emitAppAuto(EXIT);
    expect(toasts()).toEqual([]);
    await vi.advanceTimersByTimeAsync(60_000);
    bridge.controls.emitAppAuto(EXIT);
    expect(toasts()).toEqual([]);
  });

  it('tells the user again when it ends by itself after it has run well for a while', async () => {
    const bridge = await open('Pro');
    bridge.controls.emitAppAuto(EXIT);
    await vi.advanceTimersByTimeAsync(30_000);
    await vi.advanceTimersByTimeAsync(120_000);

    bridge.controls.emitAppAuto(EXIT);

    expect(toasts()).toEqual([STOPPED]);
  });

  it('waits twice as long each time, but never longer than ten minutes', async () => {
    const bridge = await open('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto');
    const waits = [30_000, 60_000, 120_000, 240_000, 480_000, 600_000, 600_000];

    let starts = 0;
    for (const wait of waits) {
      bridge.controls.emitAppAuto(EXIT);
      await vi.advanceTimersByTimeAsync(wait - 1);
      expect(start).toHaveBeenCalledTimes(starts);
      await vi.advanceTimersByTimeAsync(1);
      starts += 1;
      expect(start).toHaveBeenCalledTimes(starts);
    }
  });

  it('starts the waits over once it has run for a while', async () => {
    const bridge = await open('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto');
    bridge.controls.emitAppAuto(EXIT);
    await vi.advanceTimersByTimeAsync(30_000);
    bridge.controls.emitAppAuto(EXIT);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(start).toHaveBeenCalledTimes(2);

    await vi.advanceTimersByTimeAsync(120_000);
    bridge.controls.emitAppAuto(EXIT);
    await vi.advanceTimersByTimeAsync(30_000);

    expect(start).toHaveBeenCalledTimes(3);
  });

  it('does not start again after it ended while no group is chosen', async () => {
    const bridge = await open('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto');
    useAccounts.setState((state) =>
      state.snapshot ? { snapshot: { ...state.snapshot, app_auto_group: undefined } } : state,
    );

    bridge.controls.emitAppAuto(EXIT);
    await vi.advanceTimersByTimeAsync(3_600_000);

    expect(start).not.toHaveBeenCalled();
  });

  it('says why it could not start, and tries again later', async () => {
    const bridge = installBridge();
    await bridge.setAppAutoGroup('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto').mockRejectedValueOnce(new Error('没能启动'));
    disconnect = connect(bridge);

    await useAccounts.getState().load();

    expect(toasts()).toEqual([{ message: '没能启动', tone: 'error' }]);
    expect(appAuto().running).toBe(false);
    await vi.advanceTimersByTimeAsync(30_000);
    expect(start).toHaveBeenCalledTimes(2);
    expect(appAuto().running).toBe(true);
  });

  it('is stopped again when the group was cleared while it was starting', async () => {
    const bridge = installBridge();
    await bridge.setAppAutoGroup('Pro');
    let started: () => void = () => undefined;
    vi.spyOn(bridge, 'startAppAuto').mockImplementation(
      () =>
        new Promise((resolve) => {
          started = resolve;
        }),
    );
    const stop = vi.spyOn(bridge, 'stopAppAuto');
    await useAccounts.getState().load();
    appAuto().sync();
    useAccounts.setState((state) =>
      state.snapshot ? { snapshot: { ...state.snapshot, app_auto_group: undefined } } : state,
    );

    started();
    await vi.advanceTimersByTimeAsync(0);

    expect(stop).toHaveBeenCalledOnce();
  });
});

describe('a new default proxy', () => {
  it('starts the running task over, at once, so that it uses the proxy', async () => {
    const bridge = await open('Pro');
    const start = vi.spyOn(bridge, 'startAppAuto');
    const stop = vi.spyOn(bridge, 'stopAppAuto');

    await applyDefaultProxy('http://127.0.0.1:7890');
    expect(stop).toHaveBeenCalledOnce();
    await vi.advanceTimersByTimeAsync(10);

    expect(start).toHaveBeenCalledOnce();
    expect(appAuto().running).toBe(true);
    // Starting over on purpose is not a failure to tell about.
    expect(toasts()).toEqual([]);
  });

  it('leaves alone a task that is not running', async () => {
    const bridge = await open();
    const stop = vi.spyOn(bridge, 'stopAppAuto');

    await applyDefaultProxy('http://127.0.0.1:7890');

    expect(stop).not.toHaveBeenCalled();
    expect(bridge.controls.appAutoRunning()).toBe(false);
  });
});
