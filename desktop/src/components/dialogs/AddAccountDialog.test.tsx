import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { accountOf, useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { DialogHost } from '../DialogHost';
import { installBridge, resetApp } from '../../test/harness';
import { AddAccountDialog } from './AddAccountDialog';

async function openDialog() {
  const bridge = installBridge();
  await useAccounts.getState().load();
  useUi.getState().open({ kind: 'add-account' });
  render(<AddAccountDialog inert={false} />);
  return { bridge, user: userEvent.setup() };
}

const codeField = () => screen.findByLabelText('授权码');

beforeEach(() => {
  resetApp();
});

describe('AddAccountDialog', () => {
  it('opens the sign-in page and waits for the code the page shows', async () => {
    const { bridge } = await openDialog();
    const open = vi.spyOn(bridge, 'openUrl');
    expect(screen.getByText('正在准备…')).toBeInTheDocument();

    await codeField();

    expect(open).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/auth?mock=1');
    expect(screen.getByText('请在 60 秒内完成')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '确认' })).toBeDisabled();
  });

  it('has the cursor in the code field, so the pasted code lands there', async () => {
    await openDialog();

    const field = await codeField();

    await waitFor(() => {
      expect(field).toHaveFocus();
    });
  });

  it('shows at once that the code is being checked', async () => {
    const { bridge, user } = await openDialog();
    // The check never ends here, so how long the test machine takes cannot end it first.
    vi.spyOn(bridge, 'submitAuthCode').mockResolvedValue(undefined);
    await user.type(await codeField(), '4/0AbCdEf');

    await user.click(screen.getByRole('button', { name: '确认' }));

    expect(screen.getByRole('button', { name: '验证中…' })).toBeDisabled();
    expect(screen.getByLabelText('授权码')).toBeDisabled();
    expect(screen.getByText('正在验证授权码，通常几秒钟就好。')).toBeInTheDocument();
    expect(screen.queryByText(/秒内完成/)).not.toBeInTheDocument();
  });

  it('adds the account once the code is accepted, and shows it in the list', async () => {
    const { user } = await openDialog();

    await user.type(await codeField(), '4/0AbCdEf');
    await user.click(screen.getByRole('button', { name: '确认' }));

    expect(await screen.findByText('已添加 new.user@gmail.com')).toBeInTheDocument();
    expect(
      screen.getByText('它还没有加入轮换分组，不会参与自动轮换。可以现在选一个，也可以之后在「账号管理」里设置。'),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(accountOf(useAccounts.getState().snapshot, 'new.user@gmail.com')).toBeDefined();
    });

    await user.click(screen.getByRole('button', { name: '完成' }));
    expect(useUi.getState().dialogs).toEqual([]);
  });

  it('lets the new account join a rotation group right away', async () => {
    const { user } = await openDialog();
    await user.type(await codeField(), '4/0AbCdEf');
    await user.click(screen.getByRole('button', { name: '确认' }));
    await screen.findByText('已添加 new.user@gmail.com');

    await user.selectOptions(await screen.findByLabelText('new.user 的轮换分组'), 'Pro');

    await waitFor(() => {
      expect(accountOf(useAccounts.getState().snapshot, 'new.user@gmail.com')?.rotation_group).toBe('Pro');
    });
  });

  it('lets the new account start a group of its own', async () => {
    const { user } = await openDialog();
    await user.type(await codeField(), '4/0AbCdEf');
    await user.click(screen.getByRole('button', { name: '确认' }));
    await screen.findByText('已添加 new.user@gmail.com');

    await user.selectOptions(await screen.findByLabelText('new.user 的轮换分组'), '新建分组…');
    await user.type(screen.getByLabelText('new.user 的新分组名'), 'Team');
    await user.click(screen.getByRole('button', { name: '确定' }));

    await waitFor(() => {
      expect(accountOf(useAccounts.getState().snapshot, 'new.user@gmail.com')?.rotation_group).toBe('Team');
    });
  });

  it('checks the account as soon as it has been added, whatever was saved for it before', async () => {
    const { bridge, user } = await openDialog();
    const refresh = vi.spyOn(bridge, 'startRefresh');

    await user.type(await codeField(), '4/0AbCdEf');
    await user.click(screen.getByRole('button', { name: '确认' }));
    await screen.findByText('已添加 new.user@gmail.com');

    expect(refresh).toHaveBeenCalledWith(true, 'new.user@gmail.com');
  });

  it('says what went wrong and tries again from the start on request', async () => {
    const { user } = await openDialog();

    await user.type(await codeField(), 'bad');
    await user.click(screen.getByRole('button', { name: '确认' }));

    expect(await screen.findByText('没有添加成功')).toBeInTheDocument();
    expect(screen.getByText('授权没有完成，请重新添加')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '重试' }));
    expect(screen.getByText('正在准备…')).toBeInTheDocument();

    await user.type(await codeField(), 'good');
    await user.click(screen.getByRole('button', { name: '确认' }));
    expect(await screen.findByText('已添加 new.user@gmail.com')).toBeInTheDocument();
  });

  it('reopens the sign-in page on request', async () => {
    const { bridge, user } = await openDialog();
    const open = vi.spyOn(bridge, 'openUrl');
    await codeField();
    open.mockClear();

    await user.click(screen.getByRole('button', { name: '重新打开' }));

    expect(open).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/auth?mock=1');
  });

  describe('when the browser cannot be opened', () => {
    const LINK = 'https://accounts.google.com/o/oauth2/auth?mock=1';

    function openRefused() {
      const bridge = installBridge();
      const open = vi.spyOn(bridge, 'openUrl').mockRejectedValue(new Error('not allowed'));
      const user = userEvent.setup();
      render(<AddAccountDialog inert={false} />);
      return { open, user };
    }

    it('says so, shows the link, and still takes the code', async () => {
      openRefused();

      expect(await screen.findByLabelText('登录链接')).toHaveValue(LINK);
      expect(screen.getByText(/没能自动打开浏览器/)).toBeInTheDocument();
      expect(screen.queryByText(/已在浏览器中打开/)).not.toBeInTheDocument();
      expect(screen.getByLabelText('授权码')).toBeInTheDocument();
    });

    it('copies the link on request', async () => {
      const { user } = openRefused();

      await user.click(await screen.findByRole('button', { name: '复制链接' }));

      expect(await navigator.clipboard.readText()).toBe(LINK);
      expect(useUi.getState().toasts.map((toast) => toast.message)).toContain('已复制链接');
    });

    it('goes back to the normal wording once reopening works', async () => {
      const { open, user } = openRefused();
      await screen.findByLabelText('登录链接');
      open.mockResolvedValue(undefined);

      await user.click(screen.getByRole('button', { name: '重新打开' }));

      expect(await screen.findByText('已在浏览器中打开 Google 登录页。')).toBeInTheDocument();
      expect(screen.queryByLabelText('登录链接')).not.toBeInTheDocument();
    });
  });

  describe('inside the dialog stack', () => {
    function openStacked() {
      const bridge = installBridge();
      useUi.getState().open({ kind: 'add-account' });
      render(<DialogHost />);
      return { bridge, user: userEvent.setup(), cancel: vi.spyOn(bridge, 'cancelAddAccount') };
    }

    it('gives up the attempt when the user cancels', async () => {
      const { user, cancel } = openStacked();
      await codeField();

      await user.click(screen.getByRole('button', { name: '取消' }));

      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(cancel).toHaveBeenCalledTimes(1);
    });

    it('does not cancel anything once the account is added', async () => {
      const { user, cancel } = openStacked();
      await user.type(await codeField(), 'good');
      await user.click(screen.getByRole('button', { name: '确认' }));
      await screen.findByText('已添加 new.user@gmail.com');

      await user.click(screen.getByRole('button', { name: '完成' }));

      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(cancel).not.toHaveBeenCalled();
    });
  });

  it('reports a failure to start right away', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'startAddAccount').mockRejectedValueOnce(new Error('找不到核心程序'));

    render(<AddAccountDialog inert={false} />);

    expect(await screen.findByText('找不到核心程序')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '重试' })).toBeInTheDocument();
  });
});
