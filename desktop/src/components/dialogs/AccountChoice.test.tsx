import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { account, quotaOf } from '../../bridge/mock-data';
import { AUTO } from '../../domain/types';
import type { Account, Family } from '../../domain/types';
import { resetApp } from '../../test/harness';
import { AccountChoice } from './AccountChoice';

const geminiSpent = (email: string) =>
  account(email, { quota: quotaOf({ gw: 0, g5: 100, cw: 100, c5: 100 }) });
const allSpent = (email: string) =>
  account(email, { quota: quotaOf({ gw: 0, g5: 0, cw: 0, c5: 0 }) });

function show(accounts: Account[], family: Family | null) {
  const onChange = vi.fn<(value: string) => void>();
  render(
    <AccountChoice
      accounts={accounts}
      value={AUTO}
      onChange={onChange}
      family={family}
      model=""
      modelLocked={false}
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

    expect(shown()).toEqual([AUTO, 'full@gmail.com', 'half@gmail.com']);
  });

  it('leaves the order alone when the chosen family is not spent anywhere', () => {
    show([geminiSpent('half@gmail.com'), account('full@gmail.com')], 'claude');

    expect(shown()).toEqual([AUTO, 'half@gmail.com', 'full@gmail.com']);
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

    expect(shown()).toEqual([AUTO, 'a@gmail.com', 'b@gmail.com']);
    expect(screen.getByText('从 b 开始，额度用完自动换下一个')).toBeInTheDocument();
  });
});
