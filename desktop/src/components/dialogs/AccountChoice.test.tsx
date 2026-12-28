import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { account, quotaOf } from '../../bridge/mock-data';
import { autoTarget } from '../../domain/rotation';
import type { Account, Family } from '../../domain/types';
import { resetApp } from '../../test/harness';
import { useUi } from '../../state/ui';
import { AccountChoice } from './AccountChoice';

const geminiSpent = (email: string) =>
  account(email, { quota: quotaOf({ gw: 0, g5: 100, cw: 100, c5: 100 }) });
const allSpent = (email: string) =>
  account(email, { quota: quotaOf({ gw: 0, g5: 0, cw: 0, c5: 0 }) });

const PRO = autoTarget('Pro');
const FREE = autoTarget('Free');
const inGroup = (email: string, group: string | null, overrides: Partial<Account> = {}) =>
  account(email, { rotation_group: group, ...overrides });

function show(accounts: Account[], family: Family | null, model = '', modelLocked = false) {
  const onChange = vi.fn<(value: string) => void>();
  render(
    <AccountChoice
      accounts={accounts}
      value={PRO}
      onChange={onChange}
      family={family}
      model={model}
      modelLocked={modelLocked}
      now={Date.now()}
    />,
  );
  return onChange;
}

/** What each option stands for, in the order shown. */
const shown = (): (string | null)[] =>
  screen.getAllByRole('radio').map((radio) => radio.getAttribute('data-value'));

beforeEach(() => {
  resetApp();
});

describe('AccountChoice', () => {
  it('lists the accounts that still have quota in the chosen family first', () => {
    show([geminiSpent('half@gmail.com'), account('full@gmail.com')], 'gemini');

    expect(shown()).toEqual([PRO, 'full@gmail.com', 'half@gmail.com']);
  });

  it('lists the accounts by weekly reset time when that order is chosen', () => {
    useUi.getState().setAccountSort('weekly');
    const withWeeklyReset = (email: string, pct: number, hours: number) => {
      const reset = new Date(Date.now() + hours * 3_600_000).toISOString();
      return account(email, {
        quota: {
          state: 'ok',
          buckets: {
            gw: { pct, reset },
            g5: { pct, reset },
            cw: { pct, reset },
            c5: { pct, reset },
          },
        },
      });
    };
    show(
      [
        withWeeklyReset('full-later@gmail.com', 100, 72),
        withWeeklyReset('low-soon@gmail.com', 10, 2),
      ],
      null,
    );

    expect(shown()).toEqual([PRO, 'low-soon@gmail.com', 'full-later@gmail.com']);
  });

  it('leaves the order alone when the chosen family is not spent anywhere', () => {
    show([geminiSpent('half@gmail.com'), account('full@gmail.com')], 'claude');

    expect(shown()).toEqual([PRO, 'half@gmail.com', 'full@gmail.com']);
  });

  it('moves with the arrow keys in the order shown', async () => {
    const onChange = show([geminiSpent('half@gmail.com'), account('full@gmail.com')], 'gemini');
    const user = userEvent.setup();

    await user.click(screen.getAllByRole('radio')[0] ?? document.body);
    await user.keyboard('{ArrowDown}');

    expect(onChange).toHaveBeenLastCalledWith('full@gmail.com');
  });

  it('shows an account whose plan lists only the weekly window with the share that window has', () => {
    const weeklyOnly = account('starter@gmail.com', {
      quota: { state: 'ok', buckets: { gw: { pct: 99, reset: '2099-01-01T00:00:00Z' } } },
    });
    show([weeklyOnly], null);

    expect(screen.getByText('99%')).toBeInTheDocument();
    // Only Claude, which the plan lists nothing for, stays a dash.
    expect(screen.getAllByText('—')).toHaveLength(1);
  });

  it('starts auto rotation on the same account whatever order the list is shown in', () => {
    show([allSpent('b@gmail.com'), geminiSpent('a@gmail.com')], null);

    expect(shown()).toEqual([PRO, 'a@gmail.com', 'b@gmail.com']);
    expect(screen.getByText('从 b 开始，额度用完自动换下一个')).toBeInTheDocument();
  });
});

describe('AccountChoice rotation groups', () => {
  it('offers one automatic choice per group in use, each starting on its own best account', () => {
    show(
      [
        inGroup('p1@gmail.com', 'Pro', { quota: quotaOf({ gw: 40, g5: 40, cw: 40, c5: 40 }) }),
        inGroup('p2@gmail.com', 'Pro', { quota: quotaOf({ gw: 90, g5: 90, cw: 90, c5: 90 }) }),
        inGroup('f1@gmail.com', 'Free', { quota: quotaOf({ gw: 70, g5: 70, cw: 70, c5: 70 }) }),
        inGroup('f2@gmail.com', 'Free', { quota: quotaOf({ gw: 20, g5: 20, cw: 20, c5: 20 }) }),
        inGroup('solo@gmail.com', null),
      ],
      null,
    );

    expect(shown().slice(0, 2)).toEqual([PRO, FREE]);
    expect(screen.getByRole('radio', { name: /自动轮换 · Pro/ })).toHaveTextContent('从 p2 开始');
    expect(screen.getByRole('radio', { name: /自动轮换 · Free/ })).toHaveTextContent('从 f1 开始');
    expect(screen.getByRole('radio', { name: /自动轮换 · Pro/ })).toBeEnabled();
  });

  it('says why a group cannot be started on', () => {
    show(
      [
        inGroup('lone@gmail.com', 'Solo'),
        inGroup('x@gmail.com', 'Expired', { quota: { state: 'auth_failed' } }),
        inGroup('y@gmail.com', 'Expired', { quota: { state: 'auth_failed' } }),
      ],
      null,
    );

    const solo = screen.getByRole('radio', { name: /自动轮换 · Solo/ });
    expect(solo).toBeDisabled();
    expect(solo).toHaveTextContent('分组里至少要有 2 个账号才能自动轮换');
    const expired = screen.getByRole('radio', { name: /自动轮换 · Expired/ });
    expect(expired).toBeDisabled();
    expect(expired).toHaveTextContent('分组里的账号暂时都不能用');
  });

  describe('when no account of a group has the model chosen', () => {
    const neon = [{ id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' }];
    const sonnet = [{ id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6 (Thinking)' }];
    const accounts = () => [
      inGroup('a@gmail.com', 'Neon', { available_models: neon }),
      inGroup('b@gmail.com', 'Neon', { available_models: neon }),
      inGroup('c@gmail.com', 'Pro', { available_models: sonnet }),
      inGroup('d@gmail.com', 'Pro', { available_models: sonnet }),
    ];

    it('still offers the group while the model can change, as it does for an account', () => {
      show(accounts(), 'claude', 'claude-sonnet-4-6');

      const group = screen.getByRole('radio', { name: /自动轮换 · Neon/ });
      expect(group).toBeEnabled();
      expect(group).toHaveTextContent('从 a 开始');
    });

    it('refuses the group, and says why, once the model is fixed', () => {
      show(accounts(), 'claude', 'claude-sonnet-4-6', true);

      const group = screen.getByRole('radio', { name: /自动轮换 · Neon/ });
      expect(group).toBeDisabled();
      expect(group).toHaveTextContent('分组里没有能用的账号支持这个模型');
      expect(screen.getByRole('radio', { name: /自动轮换 · Pro/ })).toBeEnabled();
    });
  });

  it('points to the account manager while no account is in a group', () => {
    show([inGroup('a@gmail.com', null), inGroup('b@gmail.com', null)], null);

    const auto = screen.getByRole('radio', { name: /自动轮换/ });
    expect(auto).toBeDisabled();
    expect(auto).toHaveTextContent('还没有轮换分组，请先在账号管理里给账号设置分组');
    expect(shown()).toEqual(['', 'a@gmail.com', 'b@gmail.com']);
  });

  it('picks a group by click', async () => {
    const onChange = show(
      [inGroup('a@gmail.com', 'Pro'), inGroup('b@gmail.com', 'Pro'), inGroup('c@gmail.com', 'Free'), inGroup('d@gmail.com', 'Free')],
      null,
    );

    await userEvent.setup().click(screen.getByRole('radio', { name: /自动轮换 · Free/ }));

    expect(onChange).toHaveBeenCalledWith(FREE);
  });
});
