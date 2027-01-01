import { describe, expect, it } from 'vitest';
import { createMockBridge } from './mock';
import { bareTerminal, noAgyBar, sampleMigration } from './mock-setup';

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

describe('the simulated move from agy-bar', () => {
  it('finds nothing where agy-bar never was, and then has nothing to do', async () => {
    const bridge = createMockBridge();

    await expect(bridge.migrationPreview(false)).resolves.toEqual(noAgyBar());
    await expect(bridge.migrationApply(false)).resolves.toMatchObject({ found: false, applied: false });
    expect(bridge.controls.migrations()).toEqual([]);
  });

  it('previews without changing anything, and only the accounts when asked to', async () => {
    const bridge = createMockBridge({ agyBar: sampleMigration() });

    await expect(bridge.migrationPreview(false)).resolves.toMatchObject({ switch_over: true });
    await expect(bridge.migrationPreview(true)).resolves.toMatchObject({ switch_over: false });
    expect(bridge.controls.migrations()).toEqual([]);
    expect(bridge.controls.terminal()).toEqual(bareTerminal());
  });

  it('moves the accounts, takes agy-bar out and sets the terminal up, which it then undoes', async () => {
    const bridge = createMockBridge({ agyBar: sampleMigration() });

    const done = await bridge.migrationApply(false);

    expect(done).toMatchObject({ applied: true, undoable: done.record });
    expect(done.record).not.toBe('');
    expect(bridge.controls.migrations()).toEqual([false]);
    expect(bridge.controls.terminal()).toMatchObject({ agy: 'wrapped' });
    const after = await bridge.migrationPreview(false);
    expect(after.switch_over).toBe(false);
    expect(after.accounts.filter((item) => item.action === 'add' || item.action === 'pending')).toEqual([]);

    await expect(bridge.migrationRollback()).resolves.toMatchObject({ logins_removed: 3 });
    expect(bridge.controls.terminal()).toEqual(bareTerminal());
    await expect(bridge.migrationPreview(false)).resolves.toMatchObject({ switch_over: true, undoable: '' });
  });

  it('reads the logins kept in the keychain when it moves, which a preview does not', async () => {
    const bridge = createMockBridge({ agyBar: sampleMigration() });
    const preview = await bridge.migrationPreview(false);
    expect(preview.accounts.map((item) => item.action)).toContain('pending');
    expect(preview.notes.join()).toContain('钥匙串');

    const done = await bridge.migrationApply(false);

    expect(done.accounts.map((item) => item.action)).toEqual(['add', 'add', 'add', 'skip']);
    expect(done.accounts[2]).toMatchObject({ name: 'work', email: 'dave@example.com', note: '' });
    expect(done.notes.join()).not.toContain('钥匙串');
  });

  it('leaves agy-bar and the terminal as they are when only the accounts move', async () => {
    const bridge = createMockBridge({ agyBar: sampleMigration() });

    await bridge.migrationApply(true);

    expect(bridge.controls.migrations()).toEqual([true]);
    expect(bridge.controls.terminal()).toEqual(bareTerminal());
    await expect(bridge.migrationPreview(false)).resolves.toMatchObject({ switch_over: true });
  });

  it('refuses with the reason when something stands in the way, and changes nothing', async () => {
    const bridge = createMockBridge({ agyBar: sampleMigration({ blocked: 'agy 的钩子文件有问题' }) });

    await expect(bridge.migrationApply(false)).rejects.toThrow('agy 的钩子文件有问题');
    expect(bridge.controls.migrations()).toEqual([]);
  });

  it('has nothing to undo before a move', async () => {
    const bridge = createMockBridge({ agyBar: sampleMigration() });

    await expect(bridge.migrationRollback()).rejects.toThrow('没有可以撤销的迁移');
  });
});
