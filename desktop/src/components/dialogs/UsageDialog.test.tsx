import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { UsageReports } from '../../domain/usage';
import { openUsage } from '../../state/commands';
import { useUi } from '../../state/ui';
import { installBridge, resetApp } from '../../test/harness';
import { busyReports, reportOf, reportsOf, totals } from '../../test/usageFactory';
import { DialogHost } from '../DialogHost';

function show(usage: UsageReports = busyReports()) {
  const bridge = installBridge({ usage });
  render(<DialogHost />);
  return { bridge, user: userEvent.setup() };
}

function open(): void {
  act(() => {
    openUsage();
  });
}

const dialog = () => screen.findByRole('dialog', { name: '用量统计' });

/** A reading that finishes when the test says so. */
function pendingReading() {
  let finish: (reports: UsageReports) => void = () => undefined;
  const reading = new Promise<UsageReports>((resolve) => {
    finish = resolve;
  });
  return { reading, finish };
}

beforeEach(() => {
  resetApp();
});

describe('opening the usage panel', () => {
  it('reads all periods in one go and starts on the last week', async () => {
    const { bridge } = show();
    const asked = vi.spyOn(bridge, 'usage');

    open();

    const panel = await dialog();
    expect(await within(panel).findByRole('region', { name: '近 7 天的用量' })).toBeInTheDocument();
    expect(within(panel).getByRole('tab', { name: '近 7 天' })).toHaveAttribute('aria-selected', 'true');
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it('shows what the period used, with the exact count a hover away', async () => {
    show();
    open();

    const summary = await screen.findByRole('region', { name: '近 7 天的用量' });

    expect(within(summary).getByText('请求次数').nextSibling).toHaveTextContent('680次');
    expect(within(summary).getByText('命中缓存').nextSibling).toHaveTextContent('96%');
    expect(within(summary).getByText('平均响应').nextSibling).toHaveTextContent('4.4 秒');
    expect(within(summary).getByText('生成速度').nextSibling).toHaveTextContent('65tokens/秒');
    expect(within(summary).getByTitle('25,100,000 tokens')).toHaveTextContent('2,510万tokens');
  });

  it('shows progress while the first reading is under way, then the panel', async () => {
    const { bridge } = show();
    const { reading, finish } = pendingReading();
    vi.spyOn(bridge, 'usage').mockReturnValue(reading);

    open();

    const panel = await dialog();
    expect(within(panel).getByText('正在读取用量…')).toBeInTheDocument();
    expect(within(panel).queryByRole('tab')).toBeNull();
    finish(busyReports());
    expect(await within(panel).findByRole('region', { name: '近 7 天的用量' })).toBeInTheDocument();
    expect(within(panel).queryByText('正在读取用量…')).toBeNull();
  });

  it('shows the numbers of the last reading at once when opened again', async () => {
    const { bridge, user } = show();
    open();
    await user.click(await screen.findByRole('button', { name: '完成' }));
    expect(useUi.getState().dialogs).toEqual([]);
    const { reading, finish } = pendingReading();
    vi.spyOn(bridge, 'usage').mockReturnValue(reading);

    open();

    const panel = await dialog();
    expect(within(panel).getByRole('region', { name: '近 7 天的用量' })).toBeInTheDocument();
    expect(within(panel).getByText('正在更新…')).toBeInTheDocument();
    expect(within(panel).queryByText('正在读取用量…')).toBeNull();
    await act(async () => {
      finish(busyReports());
      await reading;
    });
    expect(within(panel).getByText(/^已更新 \d\d:\d\d$/)).toBeInTheDocument();
  });

  it('closes with the button', async () => {
    const { user } = show();
    open();

    await user.click(await screen.findByRole('button', { name: '完成' }));

    expect(useUi.getState().dialogs).toEqual([]);
  });
});

describe('choosing a period', () => {
  it('switches at once and reads nothing again', async () => {
    const { bridge, user } = show({
      ...busyReports(),
      today: reportOf({ period: 'today', usage: { requests: 124, input: 5_000 } }),
    });
    const asked = vi.spyOn(bridge, 'usage');
    open();
    await screen.findByRole('region', { name: '近 7 天的用量' });

    await user.click(screen.getByRole('tab', { name: '今天' }));

    const today = screen.getByRole('region', { name: '今天的用量' });
    expect(within(today).getByText('请求次数').nextSibling).toHaveTextContent('124次');
    expect(screen.getByRole('tab', { name: '今天' })).toHaveAttribute('aria-selected', 'true');
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it('forgets which bar was looked at once the period changes', async () => {
    const { user } = show();
    open();
    const week = await screen.findByRole('region', { name: '每日用量' });
    await user.hover(week.querySelectorAll('.usage-chart__bars li')[1] as Element);
    expect(week.querySelector('.usage-chart__readout')).not.toHaveTextContent(/^最高/);

    screen.getByRole('tab', { name: '近 7 天' }).focus();
    await user.keyboard('{ArrowRight}');

    const month = await screen.findByRole('region', { name: '每日用量' });
    expect(month.querySelectorAll('.usage-chart__bars li')).toHaveLength(30);
    expect(month.querySelector('.usage-chart__readout')).toHaveTextContent(/^最高/);
  });

  it('keeps the chosen period when the panel is opened again', async () => {
    const { user } = show();
    open();
    await user.click(await screen.findByRole('tab', { name: '全部' }));
    await user.click(screen.getByRole('button', { name: '完成' }));

    open();

    expect(await screen.findByRole('region', { name: '全部时间的用量' })).toBeInTheDocument();
  });
});

describe('when the numbers cannot be read', () => {
  it('says why and reads again on request', async () => {
    const { bridge, user } = show();
    vi.spyOn(bridge, 'usage').mockRejectedValueOnce(new Error('核心没有响应'));
    open();

    const panel = await dialog();
    expect(await within(panel).findByText('没能读取用量')).toBeInTheDocument();
    expect(within(panel).getByText('核心没有响应')).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: '重试' }));

    expect(await within(panel).findByRole('region', { name: '近 7 天的用量' })).toBeInTheDocument();
    expect(within(panel).queryByText('没能读取用量')).toBeNull();
  });

  it('keeps the last numbers and says the update failed', async () => {
    const { bridge, user } = show();
    open();
    const panel = await dialog();
    await within(panel).findByRole('region', { name: '近 7 天的用量' });
    vi.spyOn(bridge, 'usage').mockRejectedValueOnce(new Error('超时'));

    await user.click(within(panel).getByRole('button', { name: '刷新用量' }));

    await waitFor(() => {
      expect(within(panel).getByText('没能更新：超时（显示的是上次的数字）')).toHaveAttribute(
        'title',
        '超时',
      );
    });
    expect(within(panel).getByRole('region', { name: '近 7 天的用量' })).toBeInTheDocument();
  });
});

describe('a history without numbers to show', () => {
  it('says there is nothing yet when agy has never been used', async () => {
    show(reportsOf({ usage: { requests: 0 }, overview: { everything: totals({ requests: 0 }) } }));
    open();

    const panel = await dialog();

    expect(await within(panel).findByText('还没有用量记录')).toBeInTheDocument();
    expect(within(panel).queryByRole('tab')).toBeNull();
    expect(within(panel).queryByText(/估算费用/)).toBeNull();
  });

  it('says the format is not understood when every conversation is in an unknown layout', async () => {
    show(
      reportsOf({
        usage: { requests: 0 },
        overview: { everything: totals({ requests: 0 }) },
        coverage: { databases: 2, unrecognized: 2 },
      }),
    );
    open();

    expect(await screen.findByText('暂时没法统计')).toBeInTheDocument();
  });

  it('says a quiet period had no use, and still shows the whole history', async () => {
    const { user } = show({
      ...busyReports(),
      today: reportOf({ period: 'today', usage: { requests: 0 } }),
    });
    open();
    await user.click(await screen.findByRole('tab', { name: '今天' }));

    const summary = screen.getByRole('region', { name: '今天的用量' });
    expect(within(summary).getByText('没有用量记录')).toBeInTheDocument();
    expect(within(summary).queryByText('请求次数')).toBeNull();
    expect(screen.getByRole('region', { name: '模型' })).toHaveTextContent('这段时间没有用过模型');
    expect(screen.getByRole('region', { name: /周活跃度/ })).toBeInTheDocument();
  });
});

describe('what the numbers need said beside them', () => {
  it('warns while some conversations are not read yet', async () => {
    show(reportsOf({ usage: { requests: 5, input: 100 }, coverage: { pending: 3 } }));
    open();

    expect(await screen.findByRole('status')).toHaveTextContent('还有 3 个对话没有读完');
  });

  it('puts the cost in the footer as an estimate that is not a bill', async () => {
    show();
    open();

    const panel = await dialog();
    await within(panel).findByRole('region', { name: '近 7 天的用量' });

    expect(within(panel).getByText('估算费用 $84.79（缓存省下约 $274.79）')).toBeInTheDocument();
    expect(within(panel).getByText(/不是账单/)).toBeInTheDocument();
  });

  it('says where the numbers come from', async () => {
    show();
    open();

    expect(await screen.findByText(/不看对话内容，也不联网/)).toBeInTheDocument();
  });
});
