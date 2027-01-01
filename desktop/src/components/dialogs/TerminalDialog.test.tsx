import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { bareTerminal, sampleMigration } from '../../bridge/mock-setup';
import type { TerminalStatus } from '../../domain/terminal';
import { useMigration } from '../../state/migration';
import { useTerminal } from '../../state/terminal';
import { useUi } from '../../state/ui';
import { resetApp } from '../../test/harness';
import { openTerminal, showDialogs } from '../../test/settingsDialogs';

function terminalWith(changes: Partial<Extract<TerminalStatus, { supported: true }>>): TerminalStatus {
  const base = bareTerminal();
  if (!base.supported) throw new Error('expected a supported terminal');
  return { ...base, ...changes };
}

const ON = terminalWith({ agy: 'wrapped', commands: { 'agy-auto': 'linked', 'agy-core': 'linked' } });
const dialog = () => screen.findByRole('dialog', { name: '终端设置' });

beforeEach(() => {
  resetApp();
  useUi.setState({ home: '/Users/me' });
});

describe('the terminal commands', () => {
  it('are off to begin with, and can be turned on', async () => {
    const { bridge, user } = showDialogs();
    openTerminal();
    const panel = await dialog();
    expect(within(panel).getByText('未启用')).toBeInTheDocument();

    await user.click(within(panel).getByRole('button', { name: '启用' }));

    await waitFor(() => {
      expect(within(panel).getByText('已启用')).toBeInTheDocument();
    });
    expect(bridge.controls.terminal()).toMatchObject({ agy: 'wrapped' });
    expect(within(panel).queryByRole('button', { name: '启用' })).toBeNull();
    expect(within(panel).getByRole('button', { name: '停用' })).toBeEnabled();
  });

  it('can be turned off again once they are on', async () => {
    const { bridge, user } = showDialogs({ terminal: ON });
    openTerminal();
    const panel = await dialog();
    expect(await within(panel).findByText('已启用')).toBeInTheDocument();

    await user.click(within(panel).getByRole('button', { name: '停用' }));

    await waitFor(() => {
      expect(within(panel).getByText('未启用')).toBeInTheDocument();
    });
    expect(bridge.controls.terminal()).toMatchObject({ agy: 'plain' });
  });

  it('are offered a repair when a link has stopped working, and the repair also stays undoable', async () => {
    const { bridge, user } = showDialogs({
      terminal: terminalWith({ agy: 'wrapped', commands: { 'agy-auto': 'stale', 'agy-core': 'linked' } }),
    });
    openTerminal();
    const panel = await dialog();
    expect(await within(panel).findByText('需要修复')).toBeInTheDocument();
    expect(within(panel).getByRole('button', { name: '停用' })).toBeInTheDocument();

    await user.click(within(panel).getByRole('button', { name: '修复' }));

    await waitFor(() => {
      expect(within(panel).getByText('已启用')).toBeInTheDocument();
    });
    expect(bridge.controls.terminal()).toMatchObject({ commands: { 'agy-auto': 'linked' } });
  });

  it('leave the user’s own agy command alone and say how to use agy-auto with it', async () => {
    const { user } = showDialogs({ terminal: terminalWith({ agy: 'custom' }) });
    openTerminal();
    const panel = await dialog();

    expect(await within(panel).findByText('保留了你的 agy')).toBeInTheDocument();
    expect(within(panel).getByText(/把那条命令里的 agy 换成 agy-auto/)).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: '启用' })).toBeNull();

    await user.click(within(panel).getByRole('button', { name: '安装 agy-auto 命令' }));

    await waitFor(() => {
      expect(within(panel).getByRole('button', { name: '停用' })).toBeInTheDocument();
    });
    expect(within(panel).getByText('保留了你的 agy')).toBeInTheDocument();
  });

  it('recognizes an own agy that already runs agy-auto and offers to complete its links', async () => {
    const { bridge, user } = showDialogs({
      terminal: terminalWith({
        agy: 'custom-auto',
        commands: { 'agy-auto': 'linked', 'agy-core': 'missing' },
      }),
    });
    openTerminal();
    const panel = await dialog();

    expect(await within(panel).findByText('已用 agy-auto')).toBeInTheDocument();
    expect(within(panel).queryByText(/把那条命令里的 agy 换成 agy-auto/)).toBeNull();
    expect(within(panel).getByText(/终端命令的链接还不完整/)).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: '停用' })).toBeNull();

    await user.click(within(panel).getByRole('button', { name: '补齐终端命令' }));

    await waitFor(() => {
      expect(within(panel).queryByRole('button', { name: '补齐终端命令' })).toBeNull();
    });
    expect(bridge.controls.terminal()).toMatchObject({
      agy: 'custom-auto',
      commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
    });
    expect(within(panel).queryByRole('button', { name: '停用' })).toBeNull();
  });

  it('says when an own agy that runs agy-auto has no missing links', async () => {
    showDialogs({
      terminal: terminalWith({
        agy: 'custom-auto',
        commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
      }),
    });
    openTerminal();
    const panel = await dialog();
    expect(within(panel).getByText('已用 agy-auto')).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: /启用|修复|停用|补齐/ })).toBeNull();
  });

  it('say what they were set up in, and what is in the way or off the search path', async () => {
    showDialogs({
      terminal: terminalWith({
        agy: 'wrapped',
        commands: { 'agy-auto': 'linked', 'agy-core': 'blocked' },
        on_path: false,
      }),
    });
    openTerminal();
    const panel = await dialog();

    expect(await within(panel).findByText('设置写在 ~/.zshrc（zsh）里。')).toBeInTheDocument();
    expect(within(panel).getByText('「agy-core」这个名字已经被别的文件占用了，没有改动它。')).toBeInTheDocument();
    expect(within(panel).getByText(/需要把 ~\/\.local\/bin 加进 PATH；只用 agy 不需要/)).toBeInTheDocument();
  });

  it('say beforehand what turning them on writes, and where', async () => {
    showDialogs();
    openTerminal();
    const panel = await dialog();

    expect(await within(panel).findByText('启用时会在 ~/.zshrc（zsh）里加一小段设置，停用时拿掉。')).toBeInTheDocument();
    expect(within(panel).queryByText(/^设置写在/)).toBeNull();
  });

  it('write nothing into the shell’s start-up file where the user’s own agy command stays', async () => {
    showDialogs({
      terminal: terminalWith({
        agy: 'custom',
        commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
        on_path: false,
      }),
    });
    openTerminal();
    const panel = await dialog();

    expect(
      await within(panel).findByText('你的 agy 命令要找到 agy-auto，需要把 ~/.local/bin 加进 PATH，或者写完整路径 ~/.local/bin/agy-auto。'),
    ).toBeInTheDocument();
    expect(within(panel).queryByText(/设置写在|启用时会在/)).toBeNull();
  });

  it('are not offered where the system cannot have them', async () => {
    showDialogs({ terminal: { supported: false } });
    openTerminal();
    const panel = await dialog();

    expect(await within(panel).findByText('终端命令目前只在 macOS 上提供。')).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: /启用|修复|停用/ })).toBeNull();
  });

  it('cannot be changed while another change is under way', async () => {
    const { bridge, user } = showDialogs({ terminal: ON });
    vi.spyOn(bridge, 'terminalUninstall').mockReturnValue(new Promise(() => undefined));
    openTerminal();
    const panel = await dialog();

    await user.click(await within(panel).findByRole('button', { name: '停用' }));

    expect(within(panel).getByRole('button', { name: '停用' })).toBeDisabled();
    expect(within(panel).getByRole('radio', { name: /70%/ })).toBeDisabled();
    expect(within(panel).getByRole('checkbox', { name: /会话信息条/ })).toBeDisabled();
  });
});

describe('the auto-compaction threshold', () => {
  it('starts at the recommendation, explains the trade-offs, and switches to agy default when asked', async () => {
    const { bridge, user } = showDialogs();
    openTerminal();
    const panel = await dialog();
    expect(within(panel).getByRole('radiogroup', { name: '上下文自动压缩阈值' })).toBeInTheDocument();
    const recommended = await within(panel).findByRole('radio', { name: /70%/ });
    const agyDefault = within(panel).getByRole('radio', { name: /跟随 agy 默认/ });
    expect(recommended).toBeChecked();
    expect(agyDefault).not.toBeChecked();
    expect(
      within(panel).getByText((_content, element) => element?.textContent === '1M 模型约 73.4 万'),
    ).toBeInTheDocument();
    expect(
      within(panel).getByText((_content, element) => element?.textContent === '1M 模型约 51.2 万'),
    ).toBeInTheDocument();
    expect(within(panel).getByText(/约 77 万以上压缩时/)).toBeInTheDocument();
    expect(within(panel).getByText(/无需重启 Agy 管家/)).toBeInTheDocument();

    await user.click(agyDefault);

    await waitFor(() => {
      expect(agyDefault).toBeChecked();
    });
    expect(recommended).not.toBeChecked();
    expect(bridge.controls.compaction()).toBe('default');
  });

  it('keeps the choice where it was when it could not be saved', async () => {
    const { bridge, user } = showDialogs();
    vi.spyOn(bridge, 'setCompaction').mockRejectedValue(new Error('没能保存设置，请确认磁盘可以写入后再试'));
    openTerminal();
    const panel = await dialog();
    const recommended = await within(panel).findByRole('radio', { name: /70%/ });
    const agyDefault = within(panel).getByRole('radio', { name: /跟随 agy 默认/ });

    await user.click(agyDefault);

    await waitFor(() => {
      expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual([
        '没能保存设置，请确认磁盘可以写入后再试',
      ]);
    });
    expect(recommended).toBeChecked();
    expect(agyDefault).not.toBeChecked();
  });
});

describe('what sessions show', () => {
  it('has a switch for each, on to begin with, and changes it when asked', async () => {
    const { bridge, user } = showDialogs();
    openTerminal();
    const panel = await dialog();
    const hud = await within(panel).findByRole('checkbox', { name: /会话信息条/ });
    const title = within(panel).getByRole('checkbox', { name: /终端标题/ });
    expect(hud).toBeChecked();
    expect(title).toBeChecked();

    await user.click(hud);

    await waitFor(() => {
      expect(hud).not.toBeChecked();
    });
    expect(title).toBeChecked();
    expect(bridge.controls.display()).toEqual({ hud: false, title: true });
    expect(within(panel).getByText(/下一次启动（比如换号）时才会跟着变/)).toBeInTheDocument();
  });

  it('keeps the switch where it was when the setting could not be saved', async () => {
    const { bridge, user } = showDialogs();
    vi.spyOn(bridge, 'setDisplay').mockRejectedValue(new Error('没能保存设置，请确认磁盘可以写入后再试'));
    openTerminal();
    const panel = await dialog();
    const title = await within(panel).findByRole('checkbox', { name: /终端标题/ });

    await user.click(title);

    await waitFor(() => {
      expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual([
        '没能保存设置，请确认磁盘可以写入后再试',
      ]);
    });
    expect(title).toBeChecked();
  });
});

describe('when the settings cannot be read', () => {
  it('says why and reads them again on request', async () => {
    const { bridge, user } = showDialogs();
    const status = vi.spyOn(bridge, 'terminalStatus');
    status.mockRejectedValueOnce(new Error('找不到 Agy 核心组件，请重新安装应用'));
    openTerminal();
    const panel = await dialog();

    expect(await within(panel).findByText('没能读取终端设置：找不到 Agy 核心组件，请重新安装应用')).toBeInTheDocument();

    await user.click(within(panel).getByRole('button', { name: '重试' }));

    expect(await within(panel).findByText('未启用')).toBeInTheDocument();
  });

  it('shows that it is reading until the answer comes', async () => {
    const { bridge } = showDialogs();
    vi.spyOn(bridge, 'terminalStatus').mockReturnValue(new Promise(() => undefined));
    openTerminal();
    const panel = await dialog();

    expect(within(panel).getByText('正在读取…')).toBeInTheDocument();
    expect(useTerminal.getState().status).toBeNull();
  });
});

describe('the way into the move from agy-bar', () => {
  it('is missing where agy-bar left nothing', async () => {
    showDialogs();
    openTerminal();
    const panel = await dialog();
    await within(panel).findByText('未启用');

    expect(within(panel).queryByText('从 agy-bar 迁移')).toBeNull();
  });

  it('says what can come over, and opens the move', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    await useMigration.getState().check();
    openTerminal();
    const panel = await dialog();
    expect(
      await within(panel).findByText(/发现 agy-bar 留下的内容，有 3 个账号可以带过来/),
    ).toBeInTheDocument();

    await user.click(within(panel).getByRole('button', { name: '查看并迁移' }));

    expect(await screen.findByRole('dialog', { name: '从 agy-bar 迁移' })).toBeInTheDocument();
    expect(bridge.controls.migrations()).toEqual([]);
  });

  it('offers the undo once the move is done', async () => {
    const { bridge } = showDialogs({ agyBar: sampleMigration() });
    await bridge.migrationApply(false);
    await useMigration.getState().check();
    openTerminal();
    const panel = await dialog();

    expect(await within(panel).findByText(/已经从 agy-bar 迁移过来/)).toBeInTheDocument();
    expect(within(panel).getByRole('button', { name: '查看或撤销' })).toBeInTheDocument();
  });
});
