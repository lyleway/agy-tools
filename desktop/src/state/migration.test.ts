import { beforeEach, describe, expect, it, vi } from 'vitest';
import { sampleMigration } from '../bridge/mock-setup';
import type { MigrationPlan } from '../domain/migration';
import { installBridge, resetApp } from '../test/harness';
import { useMigration } from './migration';
import { loadMigrationDeclined } from './prefs';
import { useTerminal } from './terminal';
import { useUi } from './ui';

const phase = () => useMigration.getState().phase;
const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

/** A preview whose answer the test hands in when it likes. */
function deferred() {
  let resolve: (plan: MigrationPlan) => void = () => undefined;
  const promise = new Promise<MigrationPlan>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

beforeEach(() => {
  resetApp();
});

describe('looking for what agy-bar left', () => {
  it('keeps what it found', async () => {
    installBridge({ agyBar: sampleMigration() });

    await useMigration.getState().check();

    expect(useMigration.getState().seen).toMatchObject({ found: true, switch_over: true });
  });

  it('finds nothing to offer when the core cannot look', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    vi.spyOn(bridge, 'migrationPreview').mockRejectedValue(new Error('从 agy-bar 迁移目前只支持 macOS'));
    await useMigration.getState().check();

    expect(useMigration.getState().seen).toBeNull();
  });
});

describe('not being offered again', () => {
  it('is remembered for the next launch, and the user is told where to start it later', () => {
    useMigration.getState().decline();

    expect(useMigration.getState().declined).toBe(true);
    expect(loadMigrationDeclined()).toBe(true);
    expect(toasts()).toEqual(['好的，想迁移时，在「终端设置」里随时可以开始']);
  });
});

describe('the plan in the dialog', () => {
  it('starts with a full move and shows what it would do', async () => {
    installBridge({ agyBar: sampleMigration() });

    await useMigration.getState().begin();

    expect(phase()).toMatchObject({ kind: 'plan', plan: { switch_over: true } });
    expect(useMigration.getState().accountsOnly).toBe(false);
  });

  it('is worked out again when only the accounts are to move', async () => {
    installBridge({ agyBar: sampleMigration() });
    await useMigration.getState().begin();

    await useMigration.getState().choose(true);

    expect(useMigration.getState().accountsOnly).toBe(true);
    expect(phase()).toMatchObject({ kind: 'plan', plan: { switch_over: false } });
  });

  it('is the newest one, however late an older answer arrives', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    const slow = deferred();
    const preview = vi.spyOn(bridge, 'migrationPreview');
    preview.mockReturnValueOnce(slow.promise);
    const first = useMigration.getState().begin();
    preview.mockResolvedValueOnce(sampleMigration({ switch_over: false, notes: ['新的'] }));

    await useMigration.getState().choose(true);
    slow.resolve(sampleMigration({ notes: ['旧的'] }));
    await first;

    expect(phase()).toMatchObject({ kind: 'plan', plan: { notes: ['新的'] } });
  });

  it('says why when the core cannot look', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'migrationPreview').mockRejectedValue(new Error('从 agy-bar 迁移目前只支持 macOS'));

    await useMigration.getState().begin();

    expect(phase()).toEqual({ kind: 'failed', message: '从 agy-bar 迁移目前只支持 macOS', undoable: false });
  });
});

describe('moving', () => {
  it('imports, says it is done, and refreshes the accounts, the terminal and what is left to move', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    const accounts = vi.spyOn(bridge, 'accounts');
    const terminal = vi.spyOn(useTerminal.getState(), 'load');
    await useMigration.getState().check();
    await useMigration.getState().begin();

    await useMigration.getState().run();

    expect(phase()).toMatchObject({ kind: 'done', plan: { applied: true } });
    expect(accounts).toHaveBeenCalled();
    expect(terminal).toHaveBeenCalled();
    expect(useMigration.getState().seen).toMatchObject({ switch_over: false });
    expect(useMigration.getState().declined).toBe(false);
    expect(bridge.controls.migrations()).toEqual([false]);
  });

  it('is not offered again to whoever kept agy-bar on purpose', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    await useMigration.getState().begin();
    await useMigration.getState().choose(true);

    await useMigration.getState().run();

    expect(bridge.controls.migrations()).toEqual([true]);
    expect(useMigration.getState().declined).toBe(true);
    expect(loadMigrationDeclined()).toBe(true);
  });

  it('warns about the keychain only when a login is kept there', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    const gate = deferred();
    vi.spyOn(bridge, 'migrationApply').mockReturnValue(gate.promise);
    await useMigration.getState().begin();

    const running = useMigration.getState().run();
    expect(phase()).toEqual({ kind: 'running', doing: 'migrate', keychain: true });
    gate.resolve(sampleMigration({ applied: true }));
    await running;

    const plain = installBridge({
      agyBar: sampleMigration({ accounts: sampleMigration().accounts.filter((a) => a.action === 'add') }),
    });
    vi.spyOn(plain, 'migrationApply').mockReturnValue(new Promise(() => undefined));
    await useMigration.getState().begin();
    void useMigration.getState().run();
    expect(phase()).toEqual({ kind: 'running', doing: 'migrate', keychain: false });
  });

  it('does nothing unless there is a plan to carry out', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    const apply = vi.spyOn(bridge, 'migrationApply');

    await useMigration.getState().run();

    expect(apply).not.toHaveBeenCalled();
    expect(phase()).toEqual({ kind: 'loading' });
  });

  it('gives the reason when it cannot start, and offers no undo for what was never done', async () => {
    installBridge({ agyBar: sampleMigration({ blocked: 'agy 的钩子文件有问题' }) });
    await useMigration.getState().begin();

    await useMigration.getState().run();

    expect(phase()).toEqual({ kind: 'failed', message: 'agy 的钩子文件有问题', undoable: false });
  });

  it('offers the undo when the failed run left a record of its own', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    const preview = vi.spyOn(bridge, 'migrationPreview');
    preview.mockResolvedValueOnce(sampleMigration({ undoable: '' }));
    await useMigration.getState().begin();
    preview.mockResolvedValue(sampleMigration({ undoable: '20261219-130000' }));
    vi.spyOn(bridge, 'migrationApply').mockRejectedValue(new Error('迁移到一半没能写入文件'));

    await useMigration.getState().run();

    expect(phase()).toEqual({ kind: 'failed', message: '迁移到一半没能写入文件', undoable: true });
  });

  it('does not offer to undo an older migration for a run that failed without recording anything', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    vi.spyOn(bridge, 'migrationPreview').mockResolvedValue(sampleMigration({ undoable: '20261201-090000' }));
    await useMigration.getState().begin();
    vi.spyOn(bridge, 'migrationApply').mockRejectedValue(new Error('没能写入文件'));

    await useMigration.getState().run();

    expect(phase()).toMatchObject({ kind: 'failed', undoable: false });
  });
});

describe('undoing', () => {
  it('puts agy-bar and the terminal back, tells how much came back, and looks again', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    await useMigration.getState().begin();
    await useMigration.getState().run();

    await useMigration.getState().undo();

    expect(phase()).toMatchObject({ kind: 'undone', result: { restored: 9, logins_removed: 3 } });
    expect(bridge.controls.terminal()).toMatchObject({ agy: 'plain' });
    expect(useMigration.getState().seen).toMatchObject({ switch_over: true, undoable: '' });
  });

  it('says why it could not, and keeps offering the undo that is still possible', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    await useMigration.getState().begin();
    await useMigration.getState().run();
    vi.spyOn(bridge, 'migrationRollback').mockRejectedValue(new Error('没能还原文件'));

    await useMigration.getState().undo();

    expect(phase()).toEqual({ kind: 'failed', message: '没能还原文件', undoable: true });
  });

  it('shows the core’s reason when there is nothing to undo', async () => {
    installBridge({ agyBar: sampleMigration() });

    await useMigration.getState().undo();

    expect(phase()).toEqual({ kind: 'failed', message: '没有可以撤销的迁移', undoable: false });
  });
});
