import { screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { account } from '../../bridge/mock-data';
import { autoTarget } from '../../domain/rotation';
import { saveLaunch } from '../../state/prefs';
import { resetApp } from '../../test/harness';
import { openDialog, radio, start } from '../../test/newSessionDialog';

vi.mock('../../terminal/managed', () => import('../../test/fakeTerminal'));

beforeEach(() => {
  resetApp();
});

describe('NewSessionDialog rotation groups', () => {
  const twoGroups = () => ({
    slot_email: null,
    accounts: [
      account('a@gmail.com'),
      account('b@gmail.com'),
      account('f1@gmail.com', { rotation_group: 'Free' }),
      account('f2@gmail.com', { rotation_group: 'Free' }),
    ],
  });

  it('starts from a pinned account when none is in a group', async () => {
    const snapshot = { slot_email: null, accounts: [account('bob.work@gmail.com', { rotation_group: null })] };
    await openDialog(undefined, { snapshot });

    expect(radio('bob.work@gmail.com')).toBeChecked();
    expect(start()).toBeEnabled();
  });

  it('cannot start on auto rotation while no account is in a group', async () => {
    const snapshot = { slot_email: null, accounts: [account('bob.work@gmail.com', { rotation_group: null })] };
    const { user } = await openDialog(undefined, { snapshot });

    expect(screen.getByRole('radio', { name: /自动轮换/ })).toBeDisabled();
    await user.click(screen.getByRole('radio', { name: /自动轮换/ }));
    expect(radio('bob.work@gmail.com')).toBeChecked();
  });

  it('opens on the group chosen last time and starts a session that rotates in it', async () => {
    saveLaunch({ cwd: '/Users/me', account: autoTarget('Free'), model: '' });
    const { user, create } = await openDialog(undefined, { snapshot: twoGroups() });

    expect(screen.getByRole('radio', { name: /自动轮换 · Free/ })).toBeChecked();
    expect(screen.getByText('额度用完时，会在分组「Free」里自动换到下一个账号，并接着原来的对话继续。')).toBeInTheDocument();
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ account: 'auto:Free' }),
        expect.any(Function),
      );
    });
  });

  it('opens on the first group that can start when the group chosen last time is gone', async () => {
    saveLaunch({ cwd: '/Users/me', account: autoTarget('Retired'), model: '' });

    await openDialog(undefined, { snapshot: twoGroups() });

    expect(screen.getByRole('radio', { name: /自动轮换 · Pro/ })).toBeChecked();
  });

  it('opens on the group 默认 for the bare auto an older version remembered', async () => {
    localStorage.setItem('agy.account', JSON.stringify('auto'));
    const snapshot = {
      slot_email: null,
      accounts: [
        account('a@gmail.com'),
        account('b@gmail.com'),
        account('d1@gmail.com', { rotation_group: '默认' }),
        account('d2@gmail.com', { rotation_group: '默认' }),
      ],
    };
    const { user, create } = await openDialog(undefined, { snapshot });

    expect(screen.getByRole('radio', { name: /自动轮换 · 默认/ })).toBeChecked();
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ account: 'auto:默认' }),
        expect.any(Function),
      );
    });
  });

  it('moves from one group to the other', async () => {
    const { user, create } = await openDialog(undefined, { snapshot: twoGroups() });

    await user.click(screen.getByRole('radio', { name: /自动轮换 · Free/ }));
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ account: 'auto:Free' }),
        expect.any(Function),
      );
    });
  });

  it('does not start on a group that has a single account', async () => {
    const lonely = {
      slot_email: null,
      accounts: [account('a@gmail.com'), account('f1@gmail.com', { rotation_group: 'Free' })],
    };
    const { user } = await openDialog(undefined, { snapshot: lonely });

    expect(screen.getByRole('radio', { name: /自动轮换 · Free/ })).toBeDisabled();
    expect(screen.getByRole('radio', { name: /自动轮换 · Pro/ })).toBeDisabled();
    expect(radio('a@gmail.com')).toBeChecked();
    await user.click(screen.getByRole('radio', { name: /自动轮换 · Free/ }));
    expect(radio('a@gmail.com')).toBeChecked();
  });
});
