import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { bareTerminal, sampleMigration } from '../bridge/mock-setup';
import { installBridge, pretendToBeOnMac, resetApp } from '../test/harness';
import { useMigration } from './migration';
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

  it('looks at what agy-bar left, and sets right the terminal commands that stopped working', async () => {
    pretendToBeOnMac();
    const bridge = installBridge({ agyBar: sampleMigration(), terminal: staleLink() });

    await boot(bridge);
    await vi.waitFor(() => {
      expect(useMigration.getState().seen).not.toBeNull();
    });

    expect(useMigration.getState().seen).toMatchObject({ found: true, switch_over: true });
    expect(bridge.controls.terminal()).toMatchObject({ commands: { 'agy-auto': 'linked' } });
    expect(bootState()).toEqual({ phase: 'ready' });
  });

  it('does not touch the terminal or look for agy-bar anywhere else', async () => {
    const bridge = installBridge({ agyBar: sampleMigration(), terminal: staleLink() });
    const status = vi.spyOn(bridge, 'terminalStatus');
    const preview = vi.spyOn(bridge, 'migrationPreview');

    await boot(bridge);
    await vi.advanceTimersByTimeAsync(0);

    expect(status).not.toHaveBeenCalled();
    expect(preview).not.toHaveBeenCalled();
    expect(useMigration.getState().seen).toBeNull();
  });

  it('opens all the same when the core cannot say', async () => {
    pretendToBeOnMac();
    const bridge = installBridge();
    vi.spyOn(bridge, 'terminalStatus').mockRejectedValue(new Error('找不到 Agy 核心组件'));
    vi.spyOn(bridge, 'migrationPreview').mockRejectedValue(new Error('找不到 Agy 核心组件'));

    await boot(bridge);
    await vi.advanceTimersByTimeAsync(0);

    expect(bootState()).toEqual({ phase: 'ready' });
    expect(toasts()).toEqual([]);
  });
});
