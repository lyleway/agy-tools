import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { bareTerminal } from '../bridge/mock-setup';
import { installBridge, pretendToBeOnMac, resetApp } from '../test/harness';
import { useUi } from './ui';
import { boot } from './wiring';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const bootState = () => useUi.getState().boot;
const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('boot on a Mac', () => {
  const staleLink = () => {
    const base = bareTerminal();
    if (!base.supported) throw new Error('expected a supported terminal');
    return {
      ...base,
      agy: 'wrapped' as const,
      commands: { 'agy-auto': 'stale' as const, 'agy-core': 'linked' as const },
    };
  };

  it('sets right the terminal commands that stopped working', async () => {
    pretendToBeOnMac();
    const bridge = installBridge({ terminal: staleLink() });

    await boot(bridge);
    await vi.advanceTimersByTimeAsync(0);

    expect(bridge.controls.terminal()).toMatchObject({ commands: { 'agy-auto': 'linked' } });
    expect(bootState()).toEqual({ phase: 'ready' });
  });

  it('does not touch the terminal anywhere else', async () => {
    const bridge = installBridge({ terminal: staleLink() });
    const status = vi.spyOn(bridge, 'terminalStatus');

    await boot(bridge);
    await vi.advanceTimersByTimeAsync(0);

    expect(status).not.toHaveBeenCalled();
  });

  it('opens all the same when the core cannot say', async () => {
    pretendToBeOnMac();
    const bridge = installBridge();
    vi.spyOn(bridge, 'terminalStatus').mockRejectedValue(new Error('找不到 Agy 核心组件'));

    await boot(bridge);
    await vi.advanceTimersByTimeAsync(0);

    expect(bootState()).toEqual({ phase: 'ready' });
    expect(toasts()).toEqual([]);
  });
});
