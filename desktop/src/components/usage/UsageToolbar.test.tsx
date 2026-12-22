import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import type { UsagePeriod } from '../../domain/usage';
import { UsageToolbar } from './UsageToolbar';

const READ_AT = new Date('2026-12-18T11:10:00').getTime();

interface Shown {
  loading?: boolean;
  failure?: string;
}

function show({ loading = false, failure = '' }: Shown = {}) {
  const onRefresh = vi.fn();
  function Chooser({ first }: { first: UsagePeriod }) {
    const [period, setPeriod] = useState(first);
    return (
      <UsageToolbar
        period={period}
        onPeriod={setPeriod}
        readAt={READ_AT}
        loading={loading}
        failure={failure}
        onRefresh={onRefresh}
      />
    );
  }
  const view = render(<Chooser first="7d" />);
  return { onRefresh, user: userEvent.setup(), view, Chooser };
}

const selected = () => screen.getByRole('tab', { selected: true });

describe('the period switch', () => {
  it('names the four periods and marks the chosen one', () => {
    show();

    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual([
      '今天',
      '近 7 天',
      '近 30 天',
      '全部',
    ]);
    expect(selected()).toHaveTextContent('近 7 天');
  });

  it('chooses a period by click', async () => {
    const { user } = show();

    await user.click(screen.getByRole('tab', { name: '全部' }));

    expect(selected()).toHaveTextContent('全部');
  });

  it('puts only the chosen tab in the tab order', () => {
    show();

    expect(screen.getAllByRole('tab').map((tab) => tab.tabIndex)).toEqual([-1, 0, -1, -1]);
  });

  it('moves with the arrow keys, around both ends, and takes the focus along', async () => {
    const { user } = show();
    selected().focus();

    await user.keyboard('{ArrowRight}');
    expect(selected()).toHaveTextContent('近 30 天');
    expect(selected()).toHaveFocus();

    await user.keyboard('{ArrowRight}{ArrowRight}');
    expect(selected()).toHaveTextContent('今天');

    await user.keyboard('{ArrowLeft}');
    expect(selected()).toHaveTextContent('全部');
    expect(selected()).toHaveFocus();
  });

  it('jumps to the first and last period with Home and End', async () => {
    const { user } = show();
    selected().focus();

    await user.keyboard('{End}');
    expect(selected()).toHaveTextContent('全部');

    await user.keyboard('{Home}');
    expect(selected()).toHaveTextContent('今天');
  });

  it('ignores other keys', async () => {
    const { user } = show();
    selected().focus();

    await user.keyboard('{ArrowUp}{ArrowDown}a');

    expect(selected()).toHaveTextContent('近 7 天');
  });
});

describe('the update status', () => {
  it('says when the numbers were read', () => {
    show();

    expect(screen.getByText('已更新 11:10')).toBeInTheDocument();
  });

  it('says an update is under way, and cannot be asked for again meanwhile', () => {
    show({ loading: true });

    expect(screen.getByText('正在更新…')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '刷新用量' })).toBeDisabled();
  });

  it('says the update failed with its reason visible and still on hover', () => {
    show({ failure: '读取用量超时' });

    expect(screen.getByText('没能更新：读取用量超时（显示的是上次的数字）')).toHaveAttribute(
      'title',
      '读取用量超时',
    );
    expect(screen.getByRole('button', { name: '刷新用量' })).toBeEnabled();
  });

  it('forgets an old failure while the next update is under way', () => {
    show({ loading: true, failure: '读取用量超时' });

    expect(screen.getByText('正在更新…')).not.toHaveAttribute('title');
  });

  it('asks for a new reading with the refresh button', async () => {
    const { onRefresh, user } = show();

    await user.click(screen.getByRole('button', { name: '刷新用量' }));

    expect(onRefresh).toHaveBeenCalledTimes(1);
  });
});
