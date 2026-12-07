import { act, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useAccounts } from '../../state/accounts';
import { card, openDialog } from '../../test/accountsDialog';
import { resetApp } from '../../test/harness';

beforeEach(() => {
  resetApp();
});

/** The dialog over a backend whose refreshes stay under way until the test ends them. */
async function openDialogWithRefreshesPending() {
  const opened = await openDialog();
  vi.spyOn(opened.bridge, 'startRefresh').mockResolvedValue(undefined);
  return opened;
}

const refreshAll = () => screen.getByRole('button', { name: '立即刷新' });
const spins = (button: HTMLElement) => within(button).queryByRole('progressbar') !== null;
const refreshCardOf = (email: string) => within(card(email)).getByRole('button', { name: '刷新' });

describe('AccountsDialog while the quota is refreshed', () => {
  it('names the account whose card is refreshed, and the refresh-all button waits without spinning', async () => {
    const { user } = await openDialogWithRefreshesPending();

    await user.click(refreshCardOf('alice@gmail.com'));

    expect(screen.getByText('正在刷新 alice…')).toBeInTheDocument();
    expect(screen.queryByText('额度会在后台自动更新')).not.toBeInTheDocument();
    expect(refreshAll()).toBeDisabled();
    expect(spins(refreshAll())).toBe(false);
    expect(card('alice@gmail.com').querySelector('.spin')).not.toBeNull();
    expect(card('bob.work@gmail.com').querySelector('.spin')).toBeNull();
  });

  it('keeps its note for a full refresh, and the refresh-all button spins', async () => {
    const { user } = await openDialogWithRefreshesPending();

    await user.click(refreshAll());

    expect(screen.getByText('额度会在后台自动更新')).toBeInTheDocument();
    expect(refreshAll()).toBeDisabled();
    expect(spins(refreshAll())).toBe(true);
  });

  it('goes back to its note, and to an idle button, when the refresh ends', async () => {
    const { user } = await openDialogWithRefreshesPending();
    await user.click(refreshCardOf('alice@gmail.com'));

    await act(async () => {
      useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
      await Promise.resolve();
    });

    expect(screen.getByText('额度会在后台自动更新')).toBeInTheDocument();
    expect(refreshAll()).toBeEnabled();
    expect(spins(refreshAll())).toBe(false);
  });
});
