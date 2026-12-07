import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { RefreshEvent } from '../bridge';
import { sampleSnapshot } from '../bridge/mock-data';
import { useAccounts } from '../state/accounts';
import { installBridge, resetApp } from '../test/harness';
import { AccountsPanel } from './AccountsPanel';

beforeEach(() => {
  resetApp();
});

/** The expanded panel over a backend whose refreshes stay under way until the test ends them. */
async function showPanel() {
  const bridge = installBridge({ snapshot: sampleSnapshot() });
  vi.spyOn(bridge, 'startRefresh').mockResolvedValue(undefined);
  await useAccounts.getState().load();
  render(<AccountsPanel />);
  await userEvent.setup().click(screen.getByRole('button', { name: '展开账号面板' }));
}

const refreshAll = () => screen.getByRole('button', { name: '刷新额度' });
const spins = (button: HTMLElement) => within(button).queryByRole('progressbar') !== null;

const startRefresh = (email?: string) =>
  act(async () => {
    await useAccounts.getState().refreshQuota(true, email);
  });

const receive = (event: RefreshEvent) =>
  act(async () => {
    useAccounts.getState().handleRefresh(event);
    await Promise.resolve();
  });

describe('AccountsPanel while the quota is refreshed', () => {
  it('names the account when only that one is refreshed, and the refresh-all button waits without spinning', async () => {
    await showPanel();

    await startRefresh('alice@gmail.com');

    expect(screen.getByText('正在刷新 alice…')).toBeInTheDocument();
    expect(refreshAll()).toBeDisabled();
    expect(spins(refreshAll())).toBe(false);
  });

  it('keeps naming that account as the refresh makes progress', async () => {
    await showPanel();
    await startRefresh('alice@gmail.com');

    await receive({ event: 'progress', position: 1, total: 1, email: 'alice@gmail.com' });

    expect(screen.getByText('正在刷新 alice…')).toBeInTheDocument();
    expect(screen.queryByText(/正在更新额度/)).not.toBeInTheDocument();
  });

  it('counts the accounts of a full refresh, and the refresh-all button spins', async () => {
    await showPanel();
    await startRefresh();

    await receive({ event: 'progress', position: 2, total: 4, email: 'bob.work@gmail.com' });

    expect(screen.getByText('正在更新额度 2/4')).toBeInTheDocument();
    expect(refreshAll()).toBeDisabled();
    expect(spins(refreshAll())).toBe(true);
  });

  it('goes back to how fresh the quota is, and to an idle button, when the refresh ends', async () => {
    await showPanel();
    await startRefresh('alice@gmail.com');

    await receive({ event: 'exit', code: 0 });

    expect(screen.getByText(/^额度更新于/)).toBeInTheDocument();
    expect(refreshAll()).toBeEnabled();
    expect(spins(refreshAll())).toBe(false);
  });
});
