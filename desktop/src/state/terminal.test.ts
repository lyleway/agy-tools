import { beforeEach, describe, expect, it, vi } from 'vitest';
import { bareTerminal } from '../bridge/mock-setup';
import type { TerminalStatus } from '../domain/terminal';
import { installBridge, resetApp } from '../test/harness';
import { useTerminal } from './terminal';
import { useUi } from './ui';

const toasts = () => useUi.getState().toasts.map((toast) => ({ message: toast.message, tone: toast.tone }));

function terminalWith(changes: Partial<Extract<TerminalStatus, { supported: true }>>): TerminalStatus {
  const base = bareTerminal();
  if (!base.supported) throw new Error('expected a supported terminal');
  return { ...base, ...changes };
}

beforeEach(() => {
  resetApp();
});

describe('reading the settings', () => {
  it('keeps what is set up and what sessions show', async () => {
    installBridge();

    await useTerminal.getState().load();

    expect(useTerminal.getState()).toMatchObject({
      status: bareTerminal(),
      display: { hud: true, title: true },
      compaction: 'recommended',
      failure: '',
    });
  });

  it('keeps the reason instead of throwing when they cannot be read', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'terminalStatus').mockRejectedValue(new Error('找不到 Agy 核心组件，请重新安装应用'));

    await useTerminal.getState().load();

    expect(useTerminal.getState().failure).toBe('找不到 Agy 核心组件，请重新安装应用');
    expect(useTerminal.getState().status).toBeNull();
  });
});

describe('setting the commands up', () => {
  it('records the outcome and says the commands are in effect in new terminals', async () => {
    installBridge();

    await useTerminal.getState().install();

    expect(useTerminal.getState()).toMatchObject({ working: null, status: { agy: 'wrapped' } });
    expect(toasts()).toEqual([
      { message: '终端里的 agy 已经带上 agy管家 的功能，新打开的终端里生效', tone: 'success' },
    ]);
  });

  it('says plainly that the user’s own agy command was left alone', async () => {
    installBridge({ terminal: terminalWith({ agy: 'custom' }) });

    await useTerminal.getState().install();

    expect(toasts()).toEqual([
      { message: 'agy-auto 命令已装好，你自己设置的 agy 命令没有改动', tone: 'success' },
    ]);
  });

  it('links the missing commands for an own agy that already runs agy-auto, without a toast claiming a change to it', async () => {
    installBridge({ terminal: terminalWith({ agy: 'custom-auto' }) });

    await useTerminal.getState().install();

    expect(useTerminal.getState().status).toMatchObject({
      agy: 'custom-auto',
      commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
    });
    expect(toasts()).toEqual([
      { message: '终端命令已经链接好，你自己的 agy 配置没有改动', tone: 'success' },
    ]);
  });

  it('does not claim success when part of it could not be put in place', async () => {
    installBridge({ terminal: terminalWith({ commands: { 'agy-auto': 'blocked', 'agy-core': 'missing' } }) });

    await useTerminal.getState().install();

    expect(toasts()).toEqual([
      { message: '已经设置，但还有一部分没有就位，详情见终端设置', tone: 'info' },
    ]);
  });

  it('shows the core’s sentence when it fails, and is not busy any more', async () => {
    installBridge({ terminal: { supported: false } });

    await useTerminal.getState().install();

    expect(useTerminal.getState().working).toBeNull();
    expect(toasts()).toEqual([{ message: 'Windows 上暂不支持这个功能', tone: 'error' }]);
  });

  it('is busy only while the change is under way', async () => {
    const bridge = installBridge();
    let finish: (status: TerminalStatus) => void = () => undefined;
    vi.spyOn(bridge, 'terminalInstall').mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );

    const pending = useTerminal.getState().install();
    expect(useTerminal.getState().working).toBe('install');

    finish(bareTerminal());
    await pending;
    expect(useTerminal.getState().working).toBeNull();
  });
});

describe('taking the commands away', () => {
  it('records the outcome and says so', async () => {
    installBridge();
    await useTerminal.getState().install();

    await useTerminal.getState().uninstall();

    expect(useTerminal.getState().status).toMatchObject({ agy: 'plain' });
    expect(toasts().at(-1)).toEqual({ message: '终端命令已停用', tone: 'success' });
  });
});

describe('switching what sessions show', () => {
  it('records the answer of the core', async () => {
    installBridge();
    await useTerminal.getState().load();

    await useTerminal.getState().setDisplay('hud', false);

    expect(useTerminal.getState().display).toEqual({ hud: false, title: true });
  });

  it('keeps the switch where it was when the core refuses', async () => {
    const bridge = installBridge();
    await useTerminal.getState().load();
    vi.spyOn(bridge, 'setDisplay').mockRejectedValue(new Error('没能保存设置，请确认磁盘可以写入后再试'));

    await useTerminal.getState().setDisplay('title', false);

    expect(useTerminal.getState().display).toEqual({ hud: true, title: true });
    expect(toasts()).toEqual([{ message: '没能保存设置，请确认磁盘可以写入后再试', tone: 'error' }]);
  });
});

describe('choosing the auto-compaction threshold', () => {
  it('records the answer of the core', async () => {
    installBridge();
    await useTerminal.getState().load();

    await useTerminal.getState().setCompaction('default');

    expect(useTerminal.getState().compaction).toBe('default');
    expect(useTerminal.getState().working).toBeNull();
  });

  it('keeps the previous choice and says why when the core refuses', async () => {
    const bridge = installBridge();
    await useTerminal.getState().load();
    vi.spyOn(bridge, 'setCompaction').mockRejectedValue(
      new Error('没能保存设置，请确认磁盘可以写入后再试'),
    );

    await useTerminal.getState().setCompaction('default');

    expect(useTerminal.getState().compaction).toBe('recommended');
    expect(toasts()).toEqual([
      { message: '没能保存设置，请确认磁盘可以写入后再试', tone: 'error' },
    ]);
  });
});

describe('mending the commands at start-up', () => {
  it('links them again when the user had them and a link no longer works', async () => {
    const bridge = installBridge({
      terminal: terminalWith({ agy: 'wrapped', commands: { 'agy-auto': 'stale', 'agy-core': 'linked' } }),
    });

    await useTerminal.getState().mend();

    expect(bridge.controls.terminal()).toMatchObject({
      commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
    });
    expect(useTerminal.getState().status).toEqual(bridge.controls.terminal());
    expect(toasts()).toEqual([]);
  });

  it('links them again for an own agy command that already runs agy-auto', async () => {
    const bridge = installBridge({
      terminal: terminalWith({
        agy: 'custom-auto',
        commands: { 'agy-auto': 'linked', 'agy-core': 'missing' },
      }),
    });

    await useTerminal.getState().mend();

    expect(bridge.controls.terminal()).toMatchObject({
      agy: 'custom-auto',
      commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
    });
    expect(toasts()).toEqual([]);
  });

  it.each([
    ['never set them up', terminalWith({})],
    ['has an agy command of their own', terminalWith({ agy: 'custom', commands: { 'agy-auto': 'stale', 'agy-core': 'stale' } })],
    ['has another file in the way', terminalWith({ agy: 'wrapped', commands: { 'agy-auto': 'blocked', 'agy-core': 'stale' } })],
  ])('leaves things alone when the user %s', async (_why, terminal) => {
    const bridge = installBridge({ terminal });
    const install = vi.spyOn(bridge, 'terminalInstall');

    await useTerminal.getState().mend();

    expect(install).not.toHaveBeenCalled();
    expect(bridge.controls.terminal()).toEqual(terminal);
  });

  it('stays quiet when it cannot look', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'terminalStatus').mockRejectedValue(new Error('找不到 Agy 核心组件'));

    await expect(useTerminal.getState().mend()).resolves.toBeUndefined();

    expect(toasts()).toEqual([]);
  });
});
