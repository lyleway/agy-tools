import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { account, quotaOf, sampleSnapshot } from '../bridge/mock-data';
import type { AccountsSnapshot, Quota, SessionActivity } from '../domain/types';
import { useAccounts } from '../state/accounts';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import { installBridge, resetApp } from '../test/harness';
import { AccountsPanel } from './AccountsPanel';

const HOUR = 3_600_000;

const localDate = (date: Date): string =>
  `${String(date.getFullYear())}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;

async function showPanel(
  snapshot: AccountsSnapshot = sampleSnapshot(),
  { expanded = true }: { expanded?: boolean } = {},
) {
  const bridge = installBridge({ snapshot });
  await useAccounts.getState().load();
  render(<AccountsPanel />);
  const user = userEvent.setup();
  if (expanded && snapshot.accounts.length > 0) {
    await user.click(screen.getByRole('button', { name: '展开账号面板' }));
  }
  return { bridge, user };
}

const row = (name: string): HTMLElement => {
  const item = screen.getByText(name).closest('li');
  if (!item) throw new Error(`no row for ${name}`);
  return item;
};

const withQuota = (email: string, quota: Quota) => account(email, { quota });

/** The given names, in the order their rows appear. */
const rowOrder = (names: string[]): string[] =>
  screen
    .getAllByRole('listitem')
    .map((item) => names.find((name) => within(item).queryByText(name)) ?? '?');

beforeEach(() => {
  // Only the clock stands still, so reset countdowns come out exact.
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(Date.parse('2026-11-18T12:00:00Z'));
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('AccountsPanel', () => {
  it('shows both windows of both families for every account that has quota', async () => {
    await showPanel();

    const left = (email: string, name: string) =>
      within(row(email)).getByRole('progressbar', { name }).getAttribute('aria-valuenow');
    expect(left('alice', 'alice 的 Gemini 5 小时额度')).toBe('78');
    expect(left('alice', 'alice 的 Gemini 每周额度')).toBe('92');
    expect(left('alice', 'alice 的 Claude · GPT 5 小时额度')).toBe('100');
    expect(left('bob.work', 'bob.work 的 Gemini 5 小时额度')).toBe('12');
    expect(left('bob.work', 'bob.work 的 Gemini 每周额度')).toBe('41');
    expect(left('bob.work', 'bob.work 的 Claude · GPT 5 小时额度')).toBe('54');
    expect(left('bob.work', 'bob.work 的 Claude · GPT 每周额度')).toBe('66');
    expect(within(row('carol')).getAllByRole('progressbar')).toHaveLength(4);
  });

  it('says when each window resets, in a few characters', async () => {
    await showPanel();

    const alice = within(row('alice'));
    expect(alice.getAllByText('2时18分后')).toHaveLength(1);
    expect(alice.getByText('3时6分后')).toBeInTheDocument();
    expect(alice.getAllByText('2天4时后')).toHaveLength(2);
  });

  it('spells the reset out when hovering a window', async () => {
    await showPanel();

    const bar = within(row('alice')).getByRole('progressbar', { name: 'alice 的 Gemini 5 小时额度' });
    expect(bar.closest('.window-cell')).toHaveAttribute('title', '2 小时 18 分钟后重置');
  });

  it('shows a window that has already reset as full', async () => {
    const quota = quotaOf({ gw: 40, g5: 5, cw: 40, c5: 40 });
    quota.buckets = { ...quota.buckets, g5: { pct: 5, reset: new Date(Date.now() - HOUR).toISOString() } };
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', quota)] });

    const erin = within(row('erin'));
    expect(erin.getByRole('progressbar', { name: 'erin 的 Gemini 5 小时额度' })).toHaveAttribute(
      'aria-valuenow',
      '100',
    );
    expect(erin.getByText('已重置')).toBeInTheDocument();
  });

  it('shows a dash for a window the report does not contain', async () => {
    const quota: Quota = { state: 'ok', checked_at: Date.now() / 1000, buckets: {} };
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', quota)] });

    const bar = within(row('erin')).getByRole('progressbar', { name: 'erin 的 Gemini 每周额度' });
    expect(bar).not.toHaveAttribute('aria-valuenow');
    expect(within(row('erin')).getAllByText('—')).toHaveLength(4);
  });

  it('says on hover that the report leaves a window out, and keeps the reset time of the others', async () => {
    const quota: Quota = {
      state: 'ok',
      checked_at: Date.now() / 1000,
      buckets: { gw: { pct: 98, reset: new Date(Date.now() + 52 * HOUR).toISOString() } },
    };
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', quota)] });

    const cell = (name: string) =>
      within(row('erin')).getByRole('progressbar', { name }).closest('.window-cell');
    expect(cell('erin 的 Gemini 5 小时额度')).toHaveAttribute('title', '官方没有给出这项额度');
    expect(cell('erin 的 Claude · GPT 每周额度')).toHaveAttribute('title', '官方没有给出这项额度');
    expect(cell('erin 的 Gemini 每周额度')).toHaveAttribute('title', expect.stringMatching(/后重置$/));
  });

  it('names the two windows once above the list', async () => {
    await showPanel();

    expect(screen.getAllByText('5 小时')).toHaveLength(1);
    expect(screen.getAllByText('每周')).toHaveLength(1);
  });

  it('lists the email and each family’s models on hover', async () => {
    await showPanel();

    const title = row('alice').querySelector('button')?.getAttribute('title');
    expect(title).toBe(
      [
        'alice@gmail.com',
        'Gemini：Gemini 4 Neon、Gemini 4 Carbon、Gemini 4 Hydrogen、Orchestrator (Neon)、Gemini 3.8 Flash',
        'Claude · GPT：Claude Opus 5.5、Claude Sonnet 5.5、GPT-OSS 120B',
      ].join('\n'),
    );
  });

  it('adds the subscription summary to the hover tooltip when the account has one', async () => {
    const snapshot = sampleSnapshot();
    const bob = snapshot.accounts.find((account) => account.email === 'bob.work@gmail.com');
    if (bob?.subscription === undefined) throw new Error('sample bob has no subscription');
    const due = new Date(Date.now() + 2 * 24 * 3_600_000);
    const date = `${String(due.getFullYear())}-${String(due.getMonth() + 1).padStart(2, '0')}-${String(due.getDate()).padStart(2, '0')}`;
    bob.subscription = { ...bob.subscription, next_payment: date };
    await showPanel(snapshot);

    expect(row('bob.work').querySelector('button')?.getAttribute('title')).toBe(
      [
        'bob.work@gmail.com',
        'Gemini：Gemini 4 Hydrogen、Gemini 3.8 Flash',
        'Claude · GPT：Claude Sonnet 4.6、Claude Opus 4.6、GPT-OSS 120B',
        `订阅：Google AI Pro (5 TB) · ¥720/月 · 下次付款 ${date}（还有 2 天） · 支付卡：招商银行 Visa 尾号 1234`,
      ].join('\n'),
    );
  });

  it('flags a renewal tomorrow in ordinary and compact rows, and an overdue payment as a warning', async () => {
    const snapshot = sampleSnapshot();
    const bob = snapshot.accounts.find((account) => account.email === 'bob.work@gmail.com');
    const alice = snapshot.accounts.find((account) => account.email === 'alice@gmail.com');
    if (bob?.subscription === undefined || alice === undefined) {
      throw new Error('sample accounts are missing');
    }
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);
    const tomorrowDate = localDate(tomorrow);
    bob.subscription = { ...bob.subscription, next_payment: tomorrowDate };
    alice.subscription = {
      plan: '',
      price: '',
      period: '',
      next_payment: localDate(yesterday),
      payment_card: '',
    };
    const { user } = await showPanel(snapshot);

    const upcoming = within(row('bob.work')).getByText('明天续费');
    expect(upcoming).toHaveClass('account-row__renewal', 'tone-warn');
    expect(row('bob.work').querySelector('button')?.getAttribute('title')).toContain(
      `续费提醒：明天续费（${tomorrowDate}）`,
    );
    expect(within(row('alice')).getByText('续费已过 1 天')).toHaveClass(
      'account-row__renewal',
      'tone-low',
    );
    expect(within(row('carol')).queryByText(/续费/)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '精简账号信息' }));
    expect(within(row('bob.work')).getByText('明天续费')).toBeInTheDocument();
    expect(within(row('alice')).getByText('续费已过 1 天')).toBeInTheDocument();
  });

  it('gives only the email when no models are known yet', async () => {
    const snapshot: AccountsSnapshot = {
      slot_email: null,
      accounts: [withQuota('erin@gmail.com', { state: 'unknown' })],
    };
    await showPanel(snapshot);

    expect(row('erin').querySelector('button')).toHaveAttribute('title', 'erin@gmail.com');
  });

  it('names the rotation group of each account, but not for ones that cannot log in', async () => {
    await showPanel();

    expect(within(row('alice')).getByTitle('轮换分组：Pro')).toHaveTextContent('Pro');
    expect(within(row('bob.work')).getByTitle('轮换分组：Pro')).toBeInTheDocument();
    expect(within(row('carol')).queryByTitle(/轮换分组/)).not.toBeInTheDocument();
    expect(within(row('dave')).queryByTitle(/轮换分组/)).not.toBeInTheDocument();
  });

  it.each([
    ['auth_failed', '需要重新登录'],
    ['unsupported_region', '地区受限'],
    ['ineligible', '暂无使用资格'],
    ['unknown', '正在获取额度'],
    ['timeout', '暂时无法获取额度'],
  ] as const)('says why an account in state %s has no numbers, and draws no bars', async (state, note) => {
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', { state })] });

    const erin = within(row('erin'));
    expect(erin.getByText(note)).toBeInTheDocument();
    expect(erin.queryAllByRole('progressbar')).toHaveLength(0);
  });

  it('shows no window names when no account has numbers to show', async () => {
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', { state: 'ineligible' })] });

    expect(screen.queryByText('5 小时')).not.toBeInTheDocument();
  });

  it('tells an account that must verify itself to verify, instead of just calling it unavailable', async () => {
    const quota: Quota = {
      state: 'ineligible',
      verify_url: 'https://accounts.google.com/v3/signin/continue?plt=abc',
    };
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', quota)] });

    const erin = within(row('erin'));
    expect(erin.getByText('需验证')).toBeInTheDocument();
    expect(erin.queryByText('暂无使用资格')).not.toBeInTheDocument();
  });

  it('keeps showing old numbers and names the failure kind after a failed update', async () => {
    const quota: Quota = { ...quotaOf({ gw: 40, g5: 30, cw: 20, c5: 10 }), failure: 'timeout' };
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', quota)] });

    const erin = within(row('erin'));
    expect(erin.getByText('连接超时')).toBeInTheDocument();
    expect(erin.getByRole('progressbar', { name: 'erin 的 Gemini 5 小时额度' })).toHaveAttribute(
      'aria-valuenow',
      '30',
    );
  });

  it('suggests signing in again after repeated auth_failed probes', async () => {
    const quota: Quota = {
      ...quotaOf({ gw: 40, g5: 30, cw: 20, c5: 10 }),
      failure: 'auth_failed',
      failures: 3,
    };
    await showPanel({ slot_email: null, accounts: [withQuota('erin@gmail.com', quota)] });

    expect(within(row('erin')).getByText('需重新登录')).toBeInTheDocument();
  });

  it('says nothing about age when the numbers are current', async () => {
    await showPanel();

    expect(screen.queryByText('数据较旧')).not.toBeInTheDocument();
    expect(screen.queryByText('连接超时')).not.toBeInTheDocument();
    expect(screen.queryByText('需重新登录')).not.toBeInTheDocument();
  });

  it('says when the quota was last updated', async () => {
    await showPanel();

    expect(screen.getByText('额度更新于 4 分钟前')).toBeInTheDocument();
  });

  it('opens account management from an account row', async () => {
    const { user } = await showPanel();

    await user.click(within(row('bob.work')).getByRole('button'));

    expect(useUi.getState().dialogs).toEqual([{ kind: 'accounts' }]);
  });

  it('refreshes the quota on request', async () => {
    const { bridge, user } = await showPanel();
    const refresh = vi.spyOn(bridge, 'startRefresh');

    await user.click(screen.getByRole('button', { name: '刷新额度' }));

    expect(refresh).toHaveBeenCalledWith(true);
  });

  it('invites adding an account when there are none', async () => {
    const { user } = await showPanel({ slot_email: null, accounts: [] });

    expect(screen.getByText('还没有账号')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '添加账号' }));

    expect(useUi.getState().dialogs).toEqual([{ kind: 'add-account' }]);
  });

  it('collapses quota details into a compact summary and remembers the choice', async () => {
    const { user } = await showPanel();
    expect(screen.getByText('5 小时')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '精简账号信息' }));
    expect(screen.queryByText('5 小时')).not.toBeInTheDocument();
    expect(within(row('alice')).getByText('78%')).toBeInTheDocument();
    expect(within(row('bob.work')).getByText('12%')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '展开账号详情' }));
    expect(screen.getByText('5 小时')).toBeInTheDocument();
  });

  it('starts collapsed as a single-line summary bar and expands on click', async () => {
    const { user } = await showPanel(sampleSnapshot(), { expanded: false });

    expect(screen.queryByRole('list')).not.toBeInTheDocument();
    expect(screen.getByText('4 · 最低 8%')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '精简账号信息' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '展开账号面板' }));
    expect(screen.getByRole('list')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '精简账号信息' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '收起账号面板' }));
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });

  it('shows subscription tier badges in the sidebar account rows when known', async () => {
    const snapshot: AccountsSnapshot = {
      slot_email: 'alice@gmail.com',
      accounts: [
        account('alice@gmail.com', { tier: { id: 'g1-ultra-tier', name: 'Google AI Ultra' } }),
        account('bob@gmail.com', { tier: { id: 'g1-pro-tier', name: 'Google AI Pro' } }),
        account('carol@gmail.com', { tier: { id: 'free-tier', name: 'Antigravity' } }),
        account('dave@gmail.com'),
        // A tier learned from a session's status line has a name only.
        account('erin@gmail.com', { tier: { id: '', name: 'Google AI Plus' } }),
      ],
    };
    await showPanel(snapshot);

    expect(within(row('alice')).getByText('Ultra')).toHaveClass('tier-badge--ultra');
    expect(within(row('bob')).getByText('Pro', { selector: '.tier-badge' })).toHaveClass('tier-badge--pro');
    expect(within(row('erin')).getByText('Plus')).toHaveClass('tier-badge--plus');
    expect(within(row('carol')).getByText('Free')).toHaveClass('tier-badge--free');
    expect(row('dave').querySelector('.tier-badge')).toBeNull();
  });

  it('highlights the active session account and shows the in-use indicator only while it works', async () => {
    await showPanel();
    const id = await useSessions
      .getState()
      .start({ account: 'bob.work@gmail.com', model: '', cwd: '/Users/me' });

    const bobButton = within(row('bob.work')).getByRole('button');
    expect(bobButton).toHaveClass('is-current');
    expect(bobButton).toHaveAttribute('aria-current', 'true');
    expect(within(row('alice')).getByRole('button')).not.toHaveClass('is-current');
    expect(screen.queryByLabelText('正在使用中')).not.toBeInTheDocument();

    const report = (activity: SessionActivity) => {
      useSessions.getState().applyStatus(id, {
        mode: 'pinned',
        model: '',
        account: 'bob.work@gmail.com',
        state: 'running',
        activity,
        conversation_id: 'c-1',
        message: '',
        updated_at: Date.now() / 1000,
      });
    };
    // The agent or a subagent running uses the account; waiting for the user, a failure or
    // nothing at all does not.
    const using: Record<SessionActivity, boolean> = {
      working: true,
      subagent: true,
      starting: false,
      idle: false,
      confirm: false,
      input: false,
      review: false,
      error: false,
    };
    for (const [activity, inUse] of Object.entries(using) as [SessionActivity, boolean][]) {
      report(activity);
      await waitFor(() => {
        const indicator = within(row('bob.work')).queryByLabelText('正在使用中');
        if (inUse) expect(indicator).toBeInTheDocument();
        else expect(indicator).not.toBeInTheDocument();
      });
    }
  });

  it('lists the accounts with quota left before the ones without', async () => {
    await showPanel({
      slot_email: null,
      accounts: [
        withQuota('spent@gmail.com', quotaOf({ gw: 0, g5: 0, cw: 0, c5: 0 })),
        withQuota('login@gmail.com', { state: 'auth_failed' }),
        account('fine@gmail.com'),
      ],
    });

    expect(rowOrder(['spent', 'login', 'fine'])).toEqual(['fine', 'spent', 'login']);
  });

  it('orders by weekly reset time when toggled, updates the tray and remembers the choice', async () => {
    const withWeeklyReset = (email: string, pct: number, hours: number) => {
      const reset = new Date(Date.now() + hours * HOUR).toISOString();
      const short = new Date(Date.now() + HOUR).toISOString();
      return withQuota(email, {
        state: 'ok',
        checked_at: Date.now() / 1000,
        buckets: {
          g5: { pct, reset: short },
          gw: { pct, reset },
          c5: { pct, reset: short },
          cw: { pct, reset },
        },
      });
    };
    const { bridge, user } = await showPanel({
      slot_email: null,
      accounts: [
        withWeeklyReset('full-later@gmail.com', 100, 72),
        withWeeklyReset('low-soon@gmail.com', 10, 2),
      ],
    });
    const names = ['full-later', 'low-soon'];
    const toggle = screen.getByRole('button', { name: '按周限时间排序' });
    expect(toggle).toHaveTextContent('按周限');
    expect(toggle).toHaveAttribute('aria-pressed', 'false');
    expect(rowOrder(names)).toEqual(['full-later', 'low-soon']);

    const updateTray = vi.spyOn(bridge, 'updateTray');
    await user.click(toggle);

    expect(toggle).toHaveAttribute('aria-pressed', 'true');
    expect(rowOrder(names)).toEqual(['low-soon', 'full-later']);
    expect(updateTray).toHaveBeenCalled();
    expect(JSON.parse(localStorage.getItem('agy.accountSort') ?? 'null')).toBe('weekly');

    await user.click(toggle);

    expect(toggle).toHaveAttribute('aria-pressed', 'false');
    expect(rowOrder(names)).toEqual(['full-later', 'low-soon']);
  });

  it('moves an account back up once its spent windows have reset, without a new snapshot', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] });
    vi.setSystemTime(Date.parse('2026-11-18T12:00:00Z'));
    const spentUntilNoon10 = { pct: 0, reset: '2026-11-18T12:10:00Z' };
    await showPanel({
      slot_email: null,
      accounts: [
        withQuota('waiting@gmail.com', {
          state: 'ok',
          buckets: { gw: spentUntilNoon10, g5: spentUntilNoon10, cw: spentUntilNoon10, c5: spentUntilNoon10 },
        }),
        account('fine@gmail.com'),
      ],
    });
    expect(rowOrder(['waiting', 'fine'])).toEqual(['fine', 'waiting']);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(11 * 60_000);
    });

    expect(rowOrder(['waiting', 'fine'])).toEqual(['waiting', 'fine']);
  });
});
