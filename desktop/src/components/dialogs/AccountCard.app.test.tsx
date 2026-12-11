import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { quotaOf, sampleSnapshot } from '../../bridge/mock-data';
import type { MockApp } from '../../bridge/mock-types';
import type { AccountsSnapshot } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { installBridge, resetApp } from '../../test/harness';
import { DialogHost } from '../DialogHost';

const IN_USE = 'Antigravity 使用中';
const SWITCH = '让 Antigravity 使用此账号';

async function openAccounts(snapshot: AccountsSnapshot = sampleSnapshot(), app: MockApp = 'closed') {
  const bridge = installBridge({ snapshot, app });
  await useAccounts.getState().load();
  useUi.getState().open({ kind: 'accounts' });
  render(<DialogHost />);
  return { bridge, user: userEvent.setup() };
}

const card = (email: string): HTMLElement => {
  const item = screen.getByText(email).closest('li');
  if (!item) throw new Error(`no card for ${email}`);
  return item;
};

beforeEach(() => {
  resetApp();
});

describe('the Antigravity app on the account cards', () => {
  it('marks the account the app uses and offers the switch on every other one it can use', async () => {
    await openAccounts();

    const bob = within(card('bob.work@gmail.com'));
    expect(bob.getByText(IN_USE)).toBeInTheDocument();
    expect(bob.queryByRole('button', { name: SWITCH })).not.toBeInTheDocument();
    for (const email of ['alice@gmail.com', 'carol@gmail.com']) {
      const other = within(card(email));
      expect(other.queryByText(IN_USE)).not.toBeInTheDocument();
      expect(other.getByRole('button', { name: SWITCH })).toBeEnabled();
    }
  });

  it('offers no switch to an account the app could not sign in with', async () => {
    await openAccounts();

    expect(within(card('dave@gmail.com')).queryByRole('button', { name: SWITCH })).not.toBeInTheDocument();
  });

  it('shows nothing about the app where it cannot be switched from here', async () => {
    const snapshot = sampleSnapshot();
    delete snapshot.app_email;
    await openAccounts(snapshot);

    expect(screen.queryByText(IN_USE)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: SWITCH })).not.toBeInTheDocument();
    expect(screen.queryByText('Antigravity 桌面版')).not.toBeInTheDocument();
  });

  it('opens the installed Windows app for a manual account change', async () => {
    const snapshot = { ...sampleSnapshot(), windows_app_installed: true };
    delete snapshot.app_email;
    const { bridge, user } = await openAccounts(snapshot);
    const launch = vi.spyOn(bridge, 'openAntigravity');
    const switchAccount = vi.spyOn(bridge, 'switchApp');

    const button = screen.getByRole('button', { name: '打开桌面版换号' });
    expect(button).toHaveAccessibleDescription(/退出当前账号/);
    await user.click(button);

    expect(launch).toHaveBeenCalledOnce();
    expect(switchAccount).not.toHaveBeenCalled();
    expect(screen.queryByText(IN_USE)).not.toBeInTheDocument();
  });

  it('shows the missing Windows installation without a launch action', async () => {
    const snapshot = { ...sampleSnapshot(), windows_app_installed: false };
    delete snapshot.app_email;
    await openAccounts(snapshot);

    expect(screen.getByText('未检测到')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '打开桌面版换号' })).not.toBeInTheDocument();
  });

  it('switches the app with one click when it is not running', async () => {
    const { bridge, user } = await openAccounts();

    await user.click(within(card('alice@gmail.com')).getByRole('button', { name: SWITCH }));

    await waitFor(() => {
      expect(within(card('alice@gmail.com')).getByText(IN_USE)).toBeInTheDocument();
    });
    expect(within(card('bob.work@gmail.com')).queryByText(IN_USE)).not.toBeInTheDocument();
    expect((await bridge.accounts()).app_email).toBe('alice@gmail.com');
    expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual([
      '已让 Antigravity 使用 alice，下次打开时生效',
    ]);
  });

  it('switches a running app with one click, in place', async () => {
    const { bridge, user } = await openAccounts(sampleSnapshot(), 'live');

    await user.click(within(card('alice@gmail.com')).getByRole('button', { name: SWITCH }));

    await waitFor(() => {
      expect(within(card('alice@gmail.com')).getByText(IN_USE)).toBeInTheDocument();
    });
    expect((await bridge.accounts()).app_email).toBe('alice@gmail.com');
    expect(screen.queryByRole('dialog', { name: '让 Antigravity 改用这个账号？' })).not.toBeInTheDocument();
    expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual([
      'Antigravity 已换成 alice，无需重启',
    ]);
  });

  it('asks before quitting a running app that cannot switch in place, and switches it only once the user agrees', async () => {
    const { bridge, user } = await openAccounts(sampleSnapshot(), 'reopen');

    await user.click(within(card('alice@gmail.com')).getByRole('button', { name: SWITCH }));
    const dialog = await screen.findByRole('dialog', { name: '让 Antigravity 改用这个账号？' });
    expect(within(dialog).getByText('alice@gmail.com')).toBeInTheDocument();
    expect(within(dialog).getByText(/它正在做的事会被中断/)).toBeInTheDocument();
    expect((await bridge.accounts()).app_email).toBe('bob.work@gmail.com');

    await user.click(within(dialog).getByRole('button', { name: '取消' }));
    expect(screen.queryByRole('dialog', { name: '让 Antigravity 改用这个账号？' })).not.toBeInTheDocument();
    expect((await bridge.accounts()).app_email).toBe('bob.work@gmail.com');

    await user.click(within(card('alice@gmail.com')).getByRole('button', { name: SWITCH }));
    await user.click(
      within(await screen.findByRole('dialog', { name: '让 Antigravity 改用这个账号？' })).getByRole(
        'button',
        { name: '退出并切换' },
      ),
    );

    await waitFor(() => {
      expect(within(card('alice@gmail.com')).getByText(IN_USE)).toBeInTheDocument();
    });
    expect((await bridge.accounts()).app_email).toBe('alice@gmail.com');
    expect(screen.queryByRole('dialog', { name: '让 Antigravity 改用这个账号？' })).not.toBeInTheDocument();
  });

  it('says on the account the app uses that its quota is spent, and on no other spent one', async () => {
    const spent = sampleSnapshot();
    const none = quotaOf({ gw: 0, g5: 0, cw: 0, c5: 0 });
    for (const account of spent.accounts) {
      if (account.email === 'bob.work@gmail.com' || account.email === 'alice@gmail.com') {
        account.quota = none;
      }
    }
    await openAccounts(spent);

    expect(within(card('bob.work@gmail.com')).getByText(/额度已经用完/)).toBeInTheDocument();
    expect(within(card('alice@gmail.com')).queryByText(/额度已经用完/)).not.toBeInTheDocument();
  });

  it('keeps quiet about quota while the account the app uses still has some', async () => {
    await openAccounts();

    expect(screen.queryByText(/额度已经用完/)).not.toBeInTheDocument();
  });
});
