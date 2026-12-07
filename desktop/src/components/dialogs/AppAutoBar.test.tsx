import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { account, sampleSnapshot } from '../../bridge/mock-data';
import type { AccountsSnapshot } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { useAppAuto } from '../../state/appAuto';
import { installBridge, resetApp } from '../../test/harness';
import { AppAutoBar } from './AppAutoBar';

const PICKER = 'Antigravity 自动换号的分组';
const NONE = '不自动换号';

async function show(snapshot: AccountsSnapshot = sampleSnapshot()) {
  const bridge = installBridge({ snapshot });
  await useAccounts.getState().load();
  render(<AppAutoBar />);
  return { bridge, user: userEvent.setup() };
}

const picker = () => screen.getByRole('combobox', { name: PICKER });
const optionNames = () =>
  within(picker())
    .getAllByRole('option')
    .map((option) => option.textContent);

/** A snapshot with one account per entry of `groups`, each in the group named (null: in none). */
function snapshotOf(groups: (string | null)[], extra: Partial<AccountsSnapshot> = {}): AccountsSnapshot {
  return {
    slot_email: null,
    app_email: 'a0@gmail.com',
    accounts: groups.map((group, index) =>
      account(`a${String(index)}@gmail.com`, { rotation_group: group }),
    ),
    ...extra,
  };
}

beforeEach(() => {
  resetApp();
});

describe('the Antigravity app’s automatic switching setting', () => {
  it('starts off, offering only the groups that have at least two accounts', async () => {
    await show();

    expect(picker()).toHaveValue('');
    expect(optionNames()).toEqual([NONE, 'Pro']);
    expect(screen.getByText(/自动换到该分组里额度充足的账号，无需重启/)).toBeInTheDocument();
  });

  it('turns the switching on for the group chosen, and starts the task that does it', async () => {
    const { bridge, user } = await show();

    await user.selectOptions(picker(), 'Pro');

    await waitFor(() => {
      expect(picker()).toHaveValue('Pro');
    });
    expect((await bridge.accounts()).app_auto_group).toBe('Pro');
    expect(bridge.controls.appAutoRunning()).toBe(true);
  });

  it('turns it off again, and stops the task', async () => {
    const { bridge, user } = await show({ ...sampleSnapshot(), app_auto_group: 'Pro' });
    useAppAuto.getState().sync();
    expect(bridge.controls.appAutoRunning()).toBe(true);
    expect(picker()).toHaveValue('Pro');

    await user.selectOptions(picker(), NONE);

    await waitFor(() => {
      expect(picker()).toHaveValue('');
    });
    expect((await bridge.accounts()).app_auto_group).toBeUndefined();
    expect(bridge.controls.appAutoRunning()).toBe(false);
  });

  it('cannot be changed while the choice is being saved', async () => {
    const { bridge, user } = await show();
    let saved: (group: string | null) => void = () => undefined;
    vi.spyOn(bridge, 'setAppAutoGroup').mockImplementation(
      () =>
        new Promise((resolve) => {
          saved = resolve;
        }),
    );

    await user.selectOptions(picker(), 'Pro');
    expect(picker()).toBeDisabled();

    saved('Pro');
    await waitFor(() => {
      expect(picker()).toBeEnabled();
    });
    expect(picker()).toHaveValue('Pro');
  });

  it('says what it takes when no group has two accounts yet', async () => {
    await show(snapshotOf(['A', 'B', null]));

    expect(picker()).toBeDisabled();
    expect(optionNames()).toEqual([NONE]);
    expect(
      screen.getByText('先把至少 2 个账号设到同一个轮换分组，才能开启自动换号。'),
    ).toBeInTheDocument();
  });

  it('keeps showing a chosen group that is down to one account, and says it cannot switch', async () => {
    await show(snapshotOf(['Solo', null, 'Pair', 'Pair'], { app_auto_group: 'Solo' }));

    expect(picker()).toHaveValue('Solo');
    expect(optionNames()).toEqual([NONE, 'Pair', 'Solo']);
    expect(
      screen.getByText('「Solo」里的账号不足 2 个，暂时换不了；再给它加一个账号即可。'),
    ).toBeInTheDocument();
  });

  it('is not there where the app cannot be switched from here', async () => {
    const snapshot = sampleSnapshot();
    delete snapshot.app_email;

    await show(snapshot);

    expect(screen.queryByRole('combobox', { name: PICKER })).not.toBeInTheDocument();
  });

  it('is there for a group still chosen after the app is gone, so it can be turned off', async () => {
    const snapshot = { ...sampleSnapshot(), app_auto_group: 'Pro' };
    delete snapshot.app_email;

    await show(snapshot);

    expect(picker()).toHaveValue('Pro');
  });
});
