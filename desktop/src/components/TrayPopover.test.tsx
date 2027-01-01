import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { account, quotaOf, sampleSnapshot } from '../bridge/mock-data';
import type { Quota } from '../domain/types';
import { useAccounts } from '../state/accounts';
import { installBridge, resetApp } from '../test/harness';
import { TrayPopover } from './TrayPopover';

const localDate = (date: Date): string =>
  `${String(date.getFullYear())}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;

beforeEach(() => {
  resetApp();
});

describe('TrayPopover', () => {
  it('renders active slot, tiers, dual quota windows, and sane freshness', async () => {
    installBridge();

    render(<TrayPopover />);

    await waitFor(() => {
      expect(screen.getByText('槽位：alice')).toBeInTheDocument();
    });
    expect(screen.getByText('当前槽位')).toBeInTheDocument();
    expect(screen.getByText('Ultra')).toBeInTheDocument();
    expect(screen.getAllByText('Pro', { selector: '.tier-badge' })).toHaveLength(2);
    expect(screen.getAllByTitle('轮换分组：Pro')).toHaveLength(2);
    expect(screen.queryByText('地区可用')).not.toBeInTheDocument();
    expect(screen.queryByText(/IP:/)).not.toBeInTheDocument();
    expect(screen.getByText('支持 Gemini 4 Neon, Gemini 4 Carbon')).toBeInTheDocument();
    expect(screen.getByText('78%')).toBeInTheDocument();
    expect(screen.getByText('92%')).toBeInTheDocument();
    expect(screen.getByText('需要重新登录')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '去重登' })).toBeInTheDocument();
    expect(screen.queryByText(/\d{5,} 天前/)).not.toBeInTheDocument();
  });

  it('shows a renewal reminder badge in the tray card and keeps it while collapsed', async () => {
    const snapshot = sampleSnapshot();
    const bob = snapshot.accounts.find((account) => account.email === 'bob.work@gmail.com');
    if (bob?.subscription === undefined) throw new Error('sample bob has no subscription');
    const due = new Date();
    due.setDate(due.getDate() + 1);
    const date = localDate(due);
    bob.subscription = { ...bob.subscription, next_payment: date };
    installBridge({ snapshot });
    const user = userEvent.setup();

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('槽位：alice')).toBeInTheDocument();
    });
    const badge = screen.getByText('明天续费');
    expect(badge).toHaveClass('tray-renewal', 'tone-warn');
    expect(badge).toHaveAttribute('title', expect.stringContaining(`续费提醒：明天续费（${date}）`));

    await user.click(screen.getByRole('button', { name: '收起 bob.work' }));
    expect(screen.getByText('明天续费')).toBeInTheDocument();
  });

  it('shows each family warmup status in the tray card and keeps it while collapsed', async () => {
    const snapshot = sampleSnapshot();
    const alice = snapshot.accounts[0];
    if (alice === undefined) throw new Error('sample snapshot has no alice');
    alice.warmup = { claude: { status: 'warming' }, gemini: { status: 'warmed' } };
    installBridge({ snapshot });
    const user = userEvent.setup();

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('槽位：alice')).toBeInTheDocument();
    });
    expect(screen.getByText('预热中')).toBeInTheDocument();
    expect(screen.getByText('已自动预热')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '收起 alice' }));
    expect(screen.getByText('预热中')).toBeInTheDocument();
    expect(screen.getByText('已自动预热')).toBeInTheDocument();
  });

  it('allows collapsing and expanding account cards with compact summary', async () => {
    installBridge();
    const user = userEvent.setup();

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('槽位：alice')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: '收起 alice' }));
    expect(screen.getByText('G 78% · C 100%')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '展开 alice' }));
    expect(screen.queryByText('G 78% · C 100%')).not.toBeInTheDocument();
  });

  it('auto-refreshes stale accounts on open but respects shared cooldown', async () => {
    const fresh = sampleSnapshot();
    const freshBridge = installBridge({ snapshot: fresh });
    const freshStart = vi.spyOn(freshBridge, 'startRefresh');

    const { unmount } = render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('槽位：alice')).toBeInTheDocument();
    });
    expect(freshStart).not.toHaveBeenCalled();
    unmount();

    resetApp();
    const staleSec = Date.now() / 1000 - 40 * 60;
    const stale = {
      ...fresh,
      accounts: fresh.accounts.map((item) => ({
        ...item,
        quota: { ...item.quota, checked_at: staleSec },
      })),
    };
    const staleBridge = installBridge({ snapshot: stale });
    const staleStart = vi.spyOn(staleBridge, 'startRefresh');

    render(<TrayPopover />);
    await waitFor(() => {
      expect(staleStart).toHaveBeenCalledWith(false);
    });
  });

  it('shows refresh and relogin buttons on stale auth_failed accounts', async () => {
    const snapshot = sampleSnapshot();
    const [first] = snapshot.accounts;
    if (!first) throw new Error('missing sample account');
    snapshot.accounts[0] = {
      ...first,
      quota: { ...first.quota, failure: 'auth_failed', failures: 1 },
    };
    const bridge = installBridge({ snapshot });
    const startRefresh = vi.spyOn(bridge, 'startRefresh');
    const user = userEvent.setup();

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('登录待验证')).toBeInTheDocument();
    });

    const [firstRefresh] = screen.getAllByRole('button', { name: '刷新' });
    if (!firstRefresh) throw new Error('missing refresh button');
    expect(screen.getAllByRole('button', { name: '去重登' }).length).toBeGreaterThanOrEqual(2);
    await user.click(firstRefresh);
    expect(startRefresh).toHaveBeenCalledWith(true, first.email);
  });

  it('offers per-account header refresh and verify button when verify_url is present', async () => {
    const snapshot = sampleSnapshot();
    const verifyUrl = 'https://accounts.google.com/v3/signin/continue?plt=xyz';
    const [first] = snapshot.accounts;
    if (!first) throw new Error('missing sample account');
    snapshot.accounts[0] = {
      ...first,
      quota: { state: 'ineligible', verify_url: verifyUrl },
    };
    const bridge = installBridge({ snapshot });
    const startRefresh = vi.spyOn(bridge, 'startRefresh');
    const openUrl = vi.spyOn(bridge, 'openUrl');
    const user = userEvent.setup();

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('需先完成 Google 账号验证')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: '去验证' }));
    expect(openUrl).toHaveBeenCalledWith(verifyUrl);

    const second = snapshot.accounts[1];
    if (!second) throw new Error('missing second sample account');
    const secondLocal = second.email.split('@')[0] ?? second.email;
    await user.click(screen.getByRole('button', { name: `刷新 ${secondLocal}` }));
    expect(startRefresh).toHaveBeenCalledWith(true, second.email);
  });

  it('names the account being refreshed, and spins the refresh-all button only for a full refresh', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'startRefresh').mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('槽位：alice')).toBeInTheDocument();
    });
    const refreshAll = () => screen.getByRole('button', { name: '刷新额度' });

    await user.click(screen.getByRole('button', { name: '刷新 bob.work' }));
    expect(screen.getByText('正在刷新 bob.work…')).toBeInTheDocument();
    expect(refreshAll()).toBeDisabled();
    expect(refreshAll().querySelector('.spin')).toBeNull();

    await act(async () => {
      useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
      await Promise.resolve();
    });
    await user.click(refreshAll());
    expect(screen.getByText('正在刷新额度…')).toBeInTheDocument();
    expect(refreshAll().querySelector('.spin')).not.toBeNull();
  });

  it('lists the accounts with quota left before the ones without', async () => {
    installBridge({
      snapshot: {
        slot_email: null,
        accounts: [
          account('spent@gmail.com', { quota: quotaOf({ gw: 0, g5: 0, cw: 0, c5: 0 }) }),
          account('login@gmail.com', { quota: { state: 'auth_failed' } }),
          account('fine@gmail.com'),
        ],
      },
    });

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('fine')).toBeInTheDocument();
    });

    const follows = (first: string, second: string) =>
      Boolean(
        screen.getByText(first).compareDocumentPosition(screen.getByText(second)) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      );
    expect(follows('fine', 'spent')).toBe(true);
    expect(follows('spent', 'login')).toBe(true);
  });

  it('lists the accounts by weekly reset time when that order was chosen', async () => {
    localStorage.setItem('agy.accountSort', JSON.stringify('weekly'));
    const withWeeklyReset = (email: string, pct: number, hours: number) => {
      const reset = new Date(Date.now() + hours * 3_600_000).toISOString();
      return account(email, {
        quota: {
          state: 'ok',
          checked_at: Date.now() / 1000,
          buckets: {
            gw: { pct, reset },
            g5: { pct, reset },
            cw: { pct, reset },
            c5: { pct, reset },
          },
        },
      });
    };
    installBridge({
      snapshot: {
        slot_email: null,
        accounts: [
          withWeeklyReset('full-later@gmail.com', 100, 72),
          withWeeklyReset('low-soon@gmail.com', 10, 2),
        ],
      },
    });

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('low-soon')).toBeInTheDocument();
    });

    const follows = (first: string, second: string) =>
      Boolean(
        screen.getByText(first).compareDocumentPosition(screen.getByText(second)) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      );
    expect(follows('low-soon', 'full-later')).toBe(true);
  });

  it('hands quitting to the main window so it can ask which sessions to continue', async () => {
    const bridge = installBridge();
    const requestQuit = vi.spyOn(bridge, 'requestQuit');
    const quit = vi.spyOn(bridge, 'quit');

    render(<TrayPopover />);
    await waitFor(() => {
      expect(screen.getByText('槽位：alice')).toBeInTheDocument();
    });

    await userEvent.setup().click(screen.getByRole('button', { name: '退出' }));

    expect(requestQuit).toHaveBeenCalledTimes(1);
    expect(quit).not.toHaveBeenCalled();
  });

  it('says on hover that the report leaves a window out', async () => {
    const quota: Quota = {
      state: 'ok',
      checked_at: Date.now() / 1000,
      buckets: { gw: { pct: 98, reset: new Date(Date.now() + 52 * 3_600_000).toISOString() } },
    };
    installBridge({ snapshot: { slot_email: null, accounts: [account('erin@gmail.com', { quota })] } });

    render(<TrayPopover />);

    const windowOf = async (name: string) =>
      (await screen.findByRole('progressbar', { name })).closest('.tray-window');
    expect(await windowOf('Gemini 5 小时额度')).toHaveAttribute('title', '官方没有给出这项额度');
    expect(await windowOf('Gemini 每周额度')).not.toHaveAttribute('title');
  });
});
