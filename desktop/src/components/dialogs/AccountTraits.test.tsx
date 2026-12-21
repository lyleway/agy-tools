import { act, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { accountOf, useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { card, openDialog } from '../../test/accountsDialog';
import { resetApp } from '../../test/harness';

beforeEach(() => {
  resetApp();
});

const toasts = () => useUi.getState().toasts.map((toast) => toast.message);
const aliasBox = (email: string) =>
  within(card(email)).getByRole('textbox', { name: `${email.split('@')[0] ?? ''} 的别名` });
const weightBox = (email: string) =>
  within(card(email)).getByRole('textbox', { name: `${email.split('@')[0] ?? ''} 的权重` });
const noWeightBox = (email: string) =>
  within(card(email)).queryByRole('textbox', { name: `${email.split('@')[0] ?? ''} 的权重` });

describe('the alias and the weight on an account card', () => {
  it('shows both for an account in a rotation group, and only the alias for one in none', async () => {
    await openDialog();

    expect(aliasBox('alice@gmail.com')).toHaveValue('');
    expect(aliasBox('alice@gmail.com')).toHaveAttribute('placeholder', '没有别名');
    expect(weightBox('alice@gmail.com')).toHaveValue('50');
    expect(aliasBox('carol@gmail.com')).toBeInTheDocument();
    expect(noWeightBox('carol@gmail.com')).toBeNull();
  });

  it('shows the alias beside the account without opening the card', async () => {
    const { user } = await openDialog();
    await user.type(aliasBox('alice@gmail.com'), 'work{Enter}');

    expect(await within(card('alice@gmail.com')).findByText('别名 work')).toBeInTheDocument();
    await user.click(within(card('alice@gmail.com')).getByRole('button', { name: /收起/ }));

    expect(within(card('alice@gmail.com')).getByText('别名 work')).toBeInTheDocument();
  });

  it('saves a weight with Enter and keeps it', async () => {
    const { bridge, user } = await openDialog();

    await user.clear(weightBox('alice@gmail.com'));
    await user.type(weightBox('alice@gmail.com'), '80{Enter}');

    await waitFor(() => {
      expect(weightBox('alice@gmail.com')).toHaveValue('80');
    });
    expect(accountOf(await bridge.accounts(), 'alice@gmail.com')?.weight).toBe(80);
    expect(toasts()).toEqual([]);
  });

  it('saves what was typed when the field is left', async () => {
    const { bridge, user } = await openDialog();

    await user.type(aliasBox('bob.work@gmail.com'), 'home');
    await user.tab();

    await waitFor(async () => {
      expect(accountOf(await bridge.accounts(), 'bob.work@gmail.com')?.alias).toBe('home');
    });
  });

  it('asks the core for nothing when nothing changed', async () => {
    const { bridge, user } = await openDialog();
    const setWeight = vi.spyOn(bridge, 'setWeight');
    const setAlias = vi.spyOn(bridge, 'setAlias');

    await user.click(weightBox('alice@gmail.com'));
    await user.type(weightBox('alice@gmail.com'), '{Enter}');
    await user.click(aliasBox('alice@gmail.com'));
    await user.tab();

    expect(setWeight).not.toHaveBeenCalled();
    expect(setAlias).not.toHaveBeenCalled();
  });

  it('takes an alias away with an empty field', async () => {
    const { bridge, user } = await openDialog();
    await user.type(aliasBox('alice@gmail.com'), 'work{Enter}');
    await waitFor(() => {
      expect(aliasBox('alice@gmail.com')).toHaveValue('work');
    });

    await user.clear(aliasBox('alice@gmail.com'));
    await user.type(aliasBox('alice@gmail.com'), '{Enter}');

    await waitFor(async () => {
      expect(accountOf(await bridge.accounts(), 'alice@gmail.com')?.alias).toBe('');
    });
  });

  it('says what is wrong with a weight that is no whole number, asks the core nothing and shows the weight kept', async () => {
    const { bridge, user } = await openDialog();
    const setWeight = vi.spyOn(bridge, 'setWeight');

    await user.clear(weightBox('alice@gmail.com'));
    await user.type(weightBox('alice@gmail.com'), 'heavy{Enter}');

    await waitFor(() => {
      expect(weightBox('alice@gmail.com')).toHaveValue('50');
    });
    expect(setWeight).not.toHaveBeenCalled();
    expect(toasts()).toEqual(['权重要是 1 到 100 之间的整数']);
  });

  it('shows the core’s reason and the weight it kept when it refuses the number', async () => {
    const { user } = await openDialog();

    await user.clear(weightBox('alice@gmail.com'));
    await user.type(weightBox('alice@gmail.com'), '101{Enter}');

    await waitFor(() => {
      expect(weightBox('alice@gmail.com')).toHaveValue('50');
    });
    expect(toasts()).toEqual(['权重要在 1 到 100 之间；不想让账号参与自动换号，请把它移出轮换分组']);
  });

  it('shows whose alias it is when another account has it, and gives the alias up', async () => {
    const { user } = await openDialog();
    await user.type(aliasBox('alice@gmail.com'), 'work{Enter}');
    await waitFor(() => {
      expect(aliasBox('alice@gmail.com')).toHaveValue('work');
    });

    await user.type(aliasBox('bob.work@gmail.com'), 'work{Enter}');

    await waitFor(() => {
      expect(aliasBox('bob.work@gmail.com')).toHaveValue('');
    });
    expect(toasts()).toEqual(['别名「work」已经是 alice@gmail.com 的了，请换一个']);
  });

  it('gives an edit up with Esc, leaving the dialog open and the account as it was', async () => {
    useUi.getState().open({ kind: 'accounts' });
    const { bridge, user } = await openDialog();
    const setWeight = vi.spyOn(bridge, 'setWeight');

    await user.clear(weightBox('alice@gmail.com'));
    await user.type(weightBox('alice@gmail.com'), '80{Escape}');

    expect(weightBox('alice@gmail.com')).toHaveValue('50');
    expect(useUi.getState().dialogs.map((dialog) => dialog.kind)).toEqual(['accounts']);
    await user.tab();
    expect(setWeight).not.toHaveBeenCalled();
  });

  it('shows what the core keeps once the accounts are read again, whatever changed it', async () => {
    const { bridge } = await openDialog();

    // As when a command typed in a terminal weighs or names the account.
    await bridge.setWeight('alice@gmail.com', 70);
    await bridge.setAlias('alice@gmail.com', 'work');
    await act(() => useAccounts.getState().load());

    expect(weightBox('alice@gmail.com')).toHaveValue('70');
    expect(aliasBox('alice@gmail.com')).toHaveValue('work');
  });

  it('shows the weight in a group again once an account joins one', async () => {
    const { user } = await openDialog();
    expect(noWeightBox('carol@gmail.com')).toBeNull();

    await user.selectOptions(
      within(card('carol@gmail.com')).getByRole('combobox', { name: 'carol 的轮换分组' }),
      'Pro',
    );

    expect(await within(card('carol@gmail.com')).findByRole('textbox', { name: 'carol 的权重' })).toHaveValue('50');
  });
});
