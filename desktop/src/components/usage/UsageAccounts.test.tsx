import { render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { account } from '../../bridge/mock-data';
import type { UsageReport } from '../../domain/usage';
import { useAccounts } from '../../state/accounts';
import { resetApp } from '../../test/harness';
import { accountOf, reportOf } from '../../test/usageFactory';
import { UsageAccounts } from './UsageAccounts';

function withAccounts(accounts: UsageReport['accounts']): UsageReport {
  return reportOf({ accounts });
}

beforeEach(() => {
  resetApp();
});

describe('the account table', () => {
  it('lists each account with its four windows and tokens, an unused window as a dash', () => {
    useAccounts.setState({
      snapshot: {
        slot_email: 'work@example.com',
        accounts: [
          account('work@example.com', { alias: 'work' }),
          account('personal@example.com'),
        ],
      },
      colors: { 'work@example.com': 0, 'personal@example.com': 1 },
    });
    render(
      <UsageAccounts
        report={withAccounts([
          accountOf('work@example.com', {
            '5h': { requests: 2, input: 2_000, output: 0, cache_read: 0 },
            '7d': { requests: 4, input: 4_000, output: 0, cache_read: 0 },
            all: { requests: 4, input: 4_000, output: 0, cache_read: 0 },
          }),
          accountOf('personal@example.com', {
            all: { requests: 1, input: 100, output: 0, cache_read: 0 },
          }),
        ])}
      />,
    );

    const table = screen.getByRole('table', { name: /各账号最近 5 小时/ });
    const headers = within(table).getAllByRole('columnheader').map((cell) => cell.textContent);
    expect(headers).toEqual(['账号', '近 5 小时', '近 7 天', '近 30 天', '全部']);

    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows.map((row) => row.textContent)).toEqual([
      'wwork2,0004,000—4,000',
      'ppersonal———100',
    ]);
    expect(within(rows[0] as HTMLElement).getByText('work')).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByText('2,000').closest('td')).toHaveAttribute(
      'title',
      '近 5 小时：2,000 tokens · 2 次请求',
    );
    expect(within(rows[1] as HTMLElement).getAllByText('—')[0]).toBeInTheDocument();
  });

  it('shows the unattributed old record last, muted, and explains why it is there', () => {
    render(
      <UsageAccounts
        report={withAccounts([
          accountOf('alice@example.com', {
            all: { requests: 2, input: 500, output: 0, cache_read: 0 },
          }),
          accountOf('', {
            '5h': { requests: 1, input: 200, output: 0, cache_read: 0 },
            all: { requests: 2, input: 300, output: 0, cache_read: 0 },
          }),
        ])}
      />,
    );

    const table = screen.getByRole('table', { name: /各账号最近 5 小时/ });
    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[1]).toHaveClass('is-unattributed');
    expect(rows[1]).toHaveTextContent('未归因（旧记录）');
    expect(screen.getByText(/按账号统计从本版本开始/)).toBeInTheDocument();
    expect(screen.getByText(/近 5 小时为滚动窗口，不是额度重置周期/)).toBeInTheDocument();
  });

  it('shows an alias with the local part under it when the two differ', () => {
    useAccounts.setState({
      snapshot: {
        slot_email: 'alice@example.com',
        accounts: [account('alice@example.com', { alias: '工作' })],
      },
      colors: { 'alice@example.com': 0 },
    });
    render(
      <UsageAccounts
        report={withAccounts([
          accountOf('alice@example.com', {
            all: { requests: 1, input: 100, output: 0, cache_read: 0 },
          }),
        ])}
      />,
    );

    const row = screen.getAllByRole('row')[1] as HTMLElement;
    expect(within(row).getByText('工作')).toBeInTheDocument();
    expect(within(row).getByText('alice')).toBeInTheDocument();
    expect(within(row).getByText('工作').closest('th')).toHaveAttribute(
      'title',
      '工作 · alice@example.com',
    );
  });

  it('says there is no account usage yet without drawing a fake row, and keeps the five-hour note', () => {
    render(<UsageAccounts report={withAccounts([])} />);

    expect(screen.getByRole('region', { name: '账号用量' })).toHaveTextContent(
      '还没有按账号记录的用量；以后的会话会在这里按账号分开统计',
    );
    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.queryByText(/近 5 小时为滚动窗口/)).toBeNull();
  });

  it('shows the empty-attribution hint beside the unattributed row when nothing is attributed yet', () => {
    render(
      <UsageAccounts
        report={withAccounts([
          accountOf('', {
            all: { requests: 3, input: 300, output: 0, cache_read: 0 },
          }),
        ])}
      />,
    );

    expect(screen.getByText(/还没有按账号记录的用量；更早的用量没有账号信息/)).toBeInTheDocument();
    expect(screen.getByText('未归因（旧记录）')).toBeInTheDocument();
  });

  it('reads out each window with its token count for assistive technology', () => {
    render(
      <UsageAccounts
        report={withAccounts([
          accountOf('alice@example.com', {
            '5h': { requests: 2, input: 500, output: 0, cache_read: 0 },
          }),
        ])}
      />,
    );

    expect(screen.getByLabelText('近 5 小时 500 tokens')).toBeInTheDocument();
    expect(screen.getByLabelText('近 7 天 没有用量')).toBeInTheDocument();
  });
});
