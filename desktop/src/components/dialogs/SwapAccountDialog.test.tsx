import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { account } from '../../bridge/mock-data';
import type { MockBridge } from '../../bridge/mock-types';
import type { AccountsSnapshot } from '../../domain/types';
import { installBridge, resetApp } from '../../test/harness';
import { statusOn } from '../../test/sessionStatus';
import { useAccounts } from '../../state/accounts';
import { useSessions } from '../../state/sessions';
import { useUi } from '../../state/ui';
import { DialogHost } from '../DialogHost';

async function openDialog(
  model = '',
  snapshot?: AccountsSnapshot,
): Promise<{ id: string; user: ReturnType<typeof userEvent.setup>; bridge: MockBridge }> {
  const bridge = installBridge(snapshot ? { snapshot } : undefined);
  await useAccounts.getState().load();
  const id = await useSessions.getState().start({
    account: 'auto:Pro',
    model,
    cwd: '/Users/me/demo',
  });
  useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), model });
  useUi.getState().open({ kind: 'swap-account', sessionId: id });
  render(<DialogHost />);
  return { id, user: userEvent.setup(), bridge };
}

beforeEach(() => {
  resetApp();
});

describe('SwapAccountDialog', () => {
  it('lists usable accounts, keeps the current and unusable ones disabled, and asks for an in-place swap', async () => {
    const { id, user, bridge } = await openDialog();
    const dialog = await screen.findByRole('dialog', { name: '换个账号（原地续接）' });

    expect(within(dialog).getByRole('radio', { name: /alice/ })).toBeDisabled();
    expect(within(dialog).getByRole('radio', { name: /alice/ })).toHaveTextContent('当前正在使用');
    expect(within(dialog).getByRole('radio', { name: /dave/ })).toBeDisabled();
    expect(within(dialog).getByRole('radio', { name: /dave/ })).toHaveTextContent('需要重新登录');
    expect(within(dialog).getByRole('button', { name: '切换账号' })).toBeDisabled();

    const swap = vi.spyOn(bridge, 'swapSession');
    await user.click(within(dialog).getByRole('radio', { name: /carol/ }));
    await user.click(within(dialog).getByRole('button', { name: '切换账号' }));

    await waitFor(() => {
      expect(swap).toHaveBeenCalledWith(id, 'carol@gmail.com');
    });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('lists the accounts by weekly reset time when that order is chosen', async () => {
    useUi.getState().setAccountSort('weekly');
    const withWeeklyReset = (pct: number, hours: number) => {
      const reset = new Date(Date.now() + hours * 3_600_000).toISOString();
      return {
        state: 'ok' as const,
        checked_at: Date.now() / 1000,
        buckets: {
          gw: { pct, reset },
          g5: { pct, reset },
          cw: { pct, reset },
          c5: { pct, reset },
        },
      };
    };
    await openDialog('', {
      slot_email: null,
      accounts: [
        account('alice@gmail.com', { quota: withWeeklyReset(100, 72) }),
        account('bob@gmail.com', { quota: withWeeklyReset(10, 2) }),
      ],
    });
    const dialog = await screen.findByRole('dialog', { name: '换个账号（原地续接）' });

    const radios = within(dialog).getAllByRole('radio');
    expect(radios[0]).toHaveTextContent('bob');
    expect(radios[1]).toHaveTextContent('alice');
  });

  it('disables accounts that cannot run the model the conversation uses', async () => {
    await openDialog('gemini-4-neon-high');
    const dialog = await screen.findByRole('dialog', { name: '换个账号（原地续接）' });

    expect(within(dialog).getByRole('radio', { name: /carol/ })).toBeDisabled();
    expect(within(dialog).getByRole('radio', { name: /carol/ })).toHaveTextContent(
      '不支持当前会话的模型',
    );
  });

  it('says why the swap could not be requested and keeps the dialog open', async () => {
    const { user, bridge } = await openDialog();
    const dialog = await screen.findByRole('dialog', { name: '换个账号（原地续接）' });
    vi.spyOn(bridge, 'swapSession').mockRejectedValueOnce(new Error('会话已经结束，无法换号'));

    await user.click(within(dialog).getByRole('radio', { name: /carol/ }));
    await user.click(within(dialog).getByRole('button', { name: '切换账号' }));

    await waitFor(() => {
      expect(useUi.getState().toasts.map((toast) => toast.message)).toContain('会话已经结束，无法换号');
    });
    expect(screen.getByRole('dialog', { name: '换个账号（原地续接）' })).toBeInTheDocument();
  });
});
