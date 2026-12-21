import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { noAgyBar, sampleMigration } from '../../bridge/mock-setup';
import type { MigrationAccount } from '../../domain/migration';
import { useUi } from '../../state/ui';
import { resetApp } from '../../test/harness';
import { openMigrationWizard, showDialogs } from '../../test/settingsDialogs';

const dialog = () => screen.findByRole('dialog', { name: '从 agy-bar 迁移' });
const button = (panel: HTMLElement, name: string) => within(panel).getByRole('button', { name });

const KEYCHAIN_HINT = '如果 macOS 询问是否允许访问钥匙串，请选择「允许」。';

function onlyAccounts(...actions: MigrationAccount['action'][]): MigrationAccount[] {
  return actions.map((action, index) => ({
    name: `account${String(index)}`,
    action,
    email: `a${String(index)}@gmail.com`,
    alias: '',
    weight: 0,
    group: '',
    note: '',
  }));
}

beforeEach(() => {
  resetApp();
});

describe('the plan', () => {
  it('shows the accounts with what they bring, the settings that come over, and what changes', async () => {
    showDialogs({ agyBar: sampleMigration() });
    openMigrationWizard();
    const panel = await dialog();

    expect(await within(panel).findByText('账号（4 个）')).toBeInTheDocument();
    const accounts = within(panel).getAllByRole('listitem').slice(0, 4);
    expect(accounts[0]).toHaveTextContent('alice');
    expect(accounts[0]).toHaveTextContent('导入');
    expect(accounts[0]).toHaveTextContent('alice@gmail.com · 权重 60 · 分组 默认');
    expect(accounts[1]).toHaveTextContent('只在你手动选它时使用');
    expect(accounts[2]).toHaveTextContent('work');
    expect(accounts[2]).toHaveTextContent('登录保存在钥匙串里，迁移时才会读取');
    expect(accounts[3]).toHaveTextContent('跳过');
    expect(accounts[3]).toHaveTextContent('没有导入：这个账号没有保存登录');
    expect(within(panel).getByText('代理：手动，http://127.0.0.1:7890，这些地址直连：.corp.example')).toBeInTheDocument();
    expect(within(panel).getByText('agy管家 接手')).toBeInTheDocument();
    expect(within(panel).getByText('拿掉 agy-bar 的接入')).toBeInTheDocument();
    expect(within(panel).getByText('已经打开的终端窗口请关掉重开，新的 agy 命令才会生效')).toBeInTheDocument();
    expect(button(panel, '开始迁移')).toBeEnabled();
  });

  it('is only about the accounts when agy-bar is to stay, and then says nothing of taking it out', async () => {
    const { user } = showDialogs({ agyBar: sampleMigration() });
    openMigrationWizard();
    const panel = await dialog();

    await user.click(await within(panel).findByRole('checkbox', { name: /只带走账号/ }));

    await waitFor(() => {
      expect(within(panel).getByText(/agy-bar 保持原样，继续使用/)).toBeInTheDocument();
    });
    expect(within(panel).queryByText('拿掉 agy-bar 的接入')).toBeNull();
    expect(within(panel).queryByText('agy管家 接手')).toBeNull();
    expect(within(panel).getByRole('checkbox', { name: /只带走账号/ })).toBeChecked();
  });

  it('says where a user’s own agy command stays and how to bring it along', async () => {
    showDialogs({ agyBar: sampleMigration({ custom_agy: true }) });
    openMigrationWizard();
    const panel = await dialog();

    expect(await within(panel).findByText(/把那条命令里的 agy 换成 agy-auto/)).toBeInTheDocument();
  });

  it('gives the reason and cannot start when something stands in the way', async () => {
    showDialogs({ agyBar: sampleMigration({ blocked: 'agy 的钩子文件有问题，请先修好它' }) });
    openMigrationWizard();
    const panel = await dialog();

    expect(await within(panel).findByRole('alert')).toHaveTextContent('agy 的钩子文件有问题，请先修好它');
    expect(within(panel).queryByRole('button', { name: '开始迁移' })).toBeNull();
    // The cross in the title bar, and the one the footer is left with.
    expect(within(panel).getAllByRole('button', { name: '关闭' })).toHaveLength(2);
  });

  it('says there is nothing to move when the accounts are all here and agy-bar is out', async () => {
    showDialogs({
      agyBar: sampleMigration({ switch_over: false, accounts: onlyAccounts('exists', 'exists') }),
    });
    openMigrationWizard();
    const panel = await dialog();

    expect(await within(panel).findByText(/都已经在 agy管家 里了，没有需要迁移的内容/)).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: '开始迁移' })).toBeNull();
  });

  it('says there is nothing to move where agy-bar never was', async () => {
    showDialogs({ agyBar: noAgyBar() });
    openMigrationWizard();
    const panel = await dialog();

    expect(await within(panel).findByText('没有找到 agy-bar 留下的账号或设置，不需要迁移。')).toBeInTheDocument();
  });

  it('says why when it cannot be looked at', async () => {
    const { bridge } = showDialogs();
    vi.spyOn(bridge, 'migrationPreview').mockRejectedValue(new Error('从 agy-bar 迁移目前只支持 macOS'));
    openMigrationWizard();
    const panel = await dialog();

    expect(await within(panel).findByText('从 agy-bar 迁移目前只支持 macOS')).toBeInTheDocument();
    expect(button(panel, '重试')).toBeInTheDocument();
  });
});

describe('moving', () => {
  it('goes through the migration and says how it ended', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    openMigrationWizard();
    const panel = await dialog();

    await user.click(await within(panel).findByRole('button', { name: '开始迁移' }));

    expect(await within(panel).findByText('迁移完成')).toBeInTheDocument();
    expect(within(panel).getByText('已导入 3 个账号')).toBeInTheDocument();
    expect(within(panel).getByText(/agy-bar 接入 agy 的部分已经拿掉，由 agy管家 接手/)).toBeInTheDocument();
    expect(within(panel).getByText('ghost：没有导入：这个账号没有保存登录')).toBeInTheDocument();
    expect(bridge.controls.migrations()).toEqual([false]);
    expect(bridge.controls.terminal()).toMatchObject({ agy: 'wrapped' });
    expect(button(panel, '撤销迁移')).toBeInTheDocument();
  });

  it('cannot be closed while it runs, and tells about the keychain only when that matters', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    vi.spyOn(bridge, 'migrationApply').mockReturnValue(new Promise(() => undefined));
    openMigrationWizard();
    const panel = await dialog();

    await user.click(await within(panel).findByRole('button', { name: '开始迁移' }));

    expect(within(panel).getByText('正在迁移…')).toBeInTheDocument();
    expect(within(panel).getByText(KEYCHAIN_HINT)).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: '关闭' })).toBeNull();
    await user.keyboard('{Escape}');
    expect(screen.getByRole('dialog', { name: '从 agy-bar 迁移' })).toBeInTheDocument();
    expect(useUi.getState().dialogs).toHaveLength(1);
  });

  it('does not mention the keychain when no login is kept there', async () => {
    const { bridge, user } = showDialogs({
      agyBar: sampleMigration({ accounts: onlyAccounts('add', 'add') }),
    });
    vi.spyOn(bridge, 'migrationApply').mockReturnValue(new Promise(() => undefined));
    openMigrationWizard();
    const panel = await dialog();

    await user.click(await within(panel).findByRole('button', { name: '开始迁移' }));

    expect(within(panel).getByText('正在迁移…')).toBeInTheDocument();
    expect(within(panel).queryByText(KEYCHAIN_HINT)).toBeNull();
  });

  it('can be undone right away, and says what came back', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    openMigrationWizard();
    const panel = await dialog();
    await user.click(await within(panel).findByRole('button', { name: '开始迁移' }));
    await within(panel).findByText('迁移完成');

    await user.click(button(panel, '撤销迁移'));

    expect(await within(panel).findByText('已撤销')).toBeInTheDocument();
    expect(within(panel).getByText('还原了 9 个文件，移除了 3 个导入的账号。')).toBeInTheDocument();
    expect(bridge.controls.terminal()).toMatchObject({ agy: 'plain' });
    await user.click(button(panel, '完成'));
    expect(useUi.getState().dialogs).toEqual([]);
  });

  it('says plainly when the undo left files the user had changed since', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    vi.spyOn(bridge, 'migrationRollback').mockResolvedValue({
      restored: 7,
      kept: ['/Users/me/.zshrc'],
      logins_removed: 2,
      logins_kept: 1,
    });
    openMigrationWizard();
    const panel = await dialog();
    await user.click(await within(panel).findByRole('button', { name: '开始迁移' }));
    await within(panel).findByText('迁移完成');

    await user.click(button(panel, '撤销迁移'));

    expect(await within(panel).findByText('/Users/me/.zshrc')).toBeInTheDocument();
    expect(within(panel).getByText('这些文件在迁移之后被改过，没有动它们')).toBeInTheDocument();
    expect(within(panel).getByText(/有 1 个账号的登录在迁移之后更新过，仍保留在 agy管家 里/)).toBeInTheDocument();
  });

  it('says it did not finish, with the reason, and offers a retry', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    vi.spyOn(bridge, 'migrationApply').mockRejectedValue(new Error('没能写入终端命令，请确认磁盘与目录可以写入后再试'));
    openMigrationWizard();
    const panel = await dialog();

    await user.click(await within(panel).findByRole('button', { name: '开始迁移' }));

    expect(await within(panel).findByText('没有完成')).toBeInTheDocument();
    expect(within(panel).getByText('没能写入终端命令，请确认磁盘与目录可以写入后再试')).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: '撤销已做的改动' })).toBeNull();

    await user.click(button(panel, '重试'));

    expect(await within(panel).findByRole('button', { name: '开始迁移' })).toBeEnabled();
  });

  it('offers to undo what a failed run did leave', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    const preview = vi.spyOn(bridge, 'migrationPreview');
    preview.mockResolvedValueOnce(sampleMigration());
    vi.spyOn(bridge, 'migrationApply').mockRejectedValue(new Error('迁移到一半没能写入文件'));
    openMigrationWizard();
    const panel = await dialog();
    await within(panel).findByRole('button', { name: '开始迁移' });
    preview.mockResolvedValue(sampleMigration({ undoable: '20261219-130000' }));

    await user.click(button(panel, '开始迁移'));

    expect(await within(panel).findByText('已经做的改动可以撤销。')).toBeInTheDocument();
    expect(button(panel, '撤销已做的改动')).toBeInTheDocument();
  });
});

describe('a move made earlier', () => {
  it('can be undone from the plan, without starting another one', async () => {
    const { bridge, user } = showDialogs({ agyBar: sampleMigration() });
    await bridge.migrationApply(false);
    openMigrationWizard();
    const panel = await dialog();

    expect(await within(panel).findByText(/都已经在 agy管家 里了/)).toBeInTheDocument();
    expect(within(panel).queryByRole('button', { name: '开始迁移' })).toBeNull();

    await user.click(button(panel, '撤销上次迁移'));

    expect(await within(panel).findByText('已撤销')).toBeInTheDocument();
  });
});
