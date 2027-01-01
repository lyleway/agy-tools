import { describe, expect, it } from 'vitest';
import { createMockBridge } from './mock';
import { bareTerminal } from './mock-setup';

describe('the simulated terminal commands', () => {
  it('are set up together with the agy function, and taken away again', async () => {
    const bridge = createMockBridge();

    const set = await bridge.terminalInstall();
    expect(set).toMatchObject({
      commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
      agy: 'wrapped',
    });

    const gone = await bridge.terminalUninstall();
    expect(gone).toMatchObject({
      commands: { 'agy-auto': 'missing', 'agy-core': 'missing' },
      agy: 'plain',
    });
    expect(bridge.controls.terminal()).toEqual(gone);
  });

  it('leave the user’s own agy command and a command something else occupies alone', async () => {
    const base = bareTerminal();
    if (!base.supported) throw new Error('expected a supported terminal');
    const bridge = createMockBridge({
      terminal: { ...base, agy: 'custom', commands: { 'agy-auto': 'missing', 'agy-core': 'blocked' } },
    });

    await expect(bridge.terminalInstall()).resolves.toMatchObject({
      agy: 'custom',
      commands: { 'agy-auto': 'linked', 'agy-core': 'blocked' },
    });
    await expect(bridge.terminalUninstall()).resolves.toMatchObject({
      agy: 'custom',
      commands: { 'agy-auto': 'missing', 'agy-core': 'blocked' },
    });
  });

  it('cannot be set up where the system has no such thing', async () => {
    const bridge = createMockBridge({ terminal: { supported: false } });

    await expect(bridge.terminalInstall()).rejects.toThrow('Windows 上暂不支持这个功能');
    await expect(bridge.terminalStatus()).resolves.toEqual({ supported: false });
  });
});

describe('the simulated switches of what sessions show', () => {
  it('start on, and keep each choice', async () => {
    const bridge = createMockBridge();
    await expect(bridge.displaySettings()).resolves.toEqual({ hud: true, title: true });

    await expect(bridge.setDisplay('title', false)).resolves.toBe(false);

    await expect(bridge.displaySettings()).resolves.toEqual({ hud: true, title: false });
  });
});

describe('the simulated compaction threshold', () => {
  it('starts at the recommendation and keeps a change', async () => {
    const bridge = createMockBridge();
    await expect(bridge.compactionSettings()).resolves.toBe('recommended');

    await expect(bridge.setCompaction('default')).resolves.toBe('default');

    await expect(bridge.compactionSettings()).resolves.toBe('default');
    expect(bridge.controls.compaction()).toBe('default');
  });
});

describe('the simulated clipboard', () => {
  it('reports the configured content and keeps text written to it', async () => {
    const bridge = createMockBridge({ clipboard: { kind: 'media' } });
    await expect(bridge.clipboardRead()).resolves.toEqual({ kind: 'media' });

    await bridge.clipboardWrite('hello');

    await expect(bridge.clipboardRead()).resolves.toEqual({ kind: 'text', text: 'hello' });
    expect(bridge.controls.clipboard()).toEqual({ kind: 'text', text: 'hello' });
  });
});
