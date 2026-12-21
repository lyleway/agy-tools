import { waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { accountOf } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { card, openDialog } from '../../test/accountsDialog';
import { resetApp } from '../../test/harness';

beforeEach(() => {
  resetApp();
});

describe('AccountsDialog rotation groups', () => {
  const picker = (email: string) =>
    within(card(email)).getByRole('combobox', { name: `${email.split('@')[0] ?? ''} 的轮换分组` });
  const options = (select: HTMLElement) =>
    within(select)
      .getAllByRole('option')
      .map((item) => item.textContent);

  it('shows the group of each account, and offers none, the groups in use, and a new one', async () => {
    await openDialog();

    expect(picker('alice@gmail.com')).toHaveValue('Pro');
    expect(picker('carol@gmail.com')).toHaveValue('');
    expect(options(picker('carol@gmail.com'))).toEqual(['不参与轮换', 'Pro', '新建分组…']);
  });

  it('puts an account in an existing group', async () => {
    const { bridge, user } = await openDialog();

    await user.selectOptions(picker('carol@gmail.com'), 'Pro');

    await waitFor(() => {
      expect(picker('carol@gmail.com')).toHaveValue('Pro');
    });
    expect(accountOf(await bridge.accounts(), 'carol@gmail.com')?.rotation_group).toBe('Pro');
  });

  it('takes an account out of rotation by choosing no group', async () => {
    const { bridge, user } = await openDialog();

    await user.selectOptions(picker('alice@gmail.com'), '不参与轮换');

    await waitFor(() => {
      expect(picker('alice@gmail.com')).toHaveValue('');
    });
    expect(accountOf(await bridge.accounts(), 'alice@gmail.com')?.rotation_group).toBeNull();
  });

  it('creates a group from the card, and then offers it on every card', async () => {
    const { bridge, user } = await openDialog();

    await user.selectOptions(picker('carol@gmail.com'), '新建分组…');
    const name = within(card('carol@gmail.com')).getByRole('textbox', { name: 'carol 的新分组名' });
    expect(name).toHaveFocus();
    await user.type(name, 'Free{Enter}');

    await waitFor(() => {
      expect(picker('carol@gmail.com')).toHaveValue('Free');
    });
    expect(accountOf(await bridge.accounts(), 'carol@gmail.com')?.rotation_group).toBe('Free');
    expect(options(picker('alice@gmail.com'))).toEqual(['不参与轮换', 'Pro', 'Free', '新建分组…']);
  });

  it('cannot confirm an empty name, and stops typing a name at the length the core accepts', async () => {
    const { user } = await openDialog();

    await user.selectOptions(picker('carol@gmail.com'), '新建分组…');
    const carol = within(card('carol@gmail.com'));
    expect(carol.getByRole('button', { name: '确定' })).toBeDisabled();
    await user.type(carol.getByRole('textbox', { name: 'carol 的新分组名' }), 'x'.repeat(30));

    expect(carol.getByRole('textbox', { name: 'carol 的新分组名' })).toHaveValue('x'.repeat(24));
  });

  it('gives the new group up with Esc, leaving the dialog open and the account as it was', async () => {
    useUi.getState().open({ kind: 'accounts' });
    const { user } = await openDialog();

    await user.selectOptions(picker('carol@gmail.com'), '新建分组…');
    await user.keyboard('Free{Escape}');

    expect(within(card('carol@gmail.com')).queryByRole('textbox', { name: 'carol 的新分组名' })).not.toBeInTheDocument();
    expect(picker('carol@gmail.com')).toHaveValue('');
    expect(useUi.getState().dialogs.map((dialog) => dialog.kind)).toEqual(['accounts']);
  });

  it('keeps the name being typed, and says why, when it cannot be saved', async () => {
    const { bridge, user } = await openDialog();
    vi.spyOn(bridge, 'setRotationGroup').mockRejectedValueOnce(new Error('没能保存'));

    await user.selectOptions(picker('carol@gmail.com'), '新建分组…');
    const carol = within(card('carol@gmail.com'));
    await user.type(carol.getByRole('textbox', { name: 'carol 的新分组名' }), 'Free{Enter}');

    await waitFor(() => {
      expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual(['没能保存']);
    });
    expect(carol.getByRole('textbox', { name: 'carol 的新分组名' })).toHaveValue('Free');
  });

  it('still shows, and lets the user change, the group of an account that cannot be used now', async () => {
    const { user } = await openDialog();

    expect(picker('dave@gmail.com')).toBeEnabled();
    expect(picker('dave@gmail.com')).toHaveValue('Pro');
    await user.selectOptions(picker('dave@gmail.com'), '不参与轮换');
    await waitFor(() => {
      expect(picker('dave@gmail.com')).toHaveValue('');
    });
  });
});
