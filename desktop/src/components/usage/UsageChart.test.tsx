import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { niceScale } from '../../domain/usageChart';
import { tokens } from '../../domain/usageFormat';
import { reportOf } from '../../test/usageFactory';
import { UsageChart } from './UsageChart';

const DAILY = { '2026-12-16': 4_000_000, '2026-12-17': 9_100_000, '2026-12-18': 12_000_000 };
const WEEK = reportOf({ period: '7d', overview: { daily_tokens: DAILY } });

const bars = (container: HTMLElement) => [...container.querySelectorAll('.usage-chart__bars li')];
const readout = () => document.querySelector('.usage-chart__readout');

describe('the chart', () => {
  it('draws a bar for every day of the period, the last one being today', () => {
    const { container } = render(<UsageChart report={WEEK} />);

    expect(screen.getByRole('region', { name: '每日用量' })).toBeInTheDocument();
    expect(bars(container)).toHaveLength(7);
    expect(screen.getByText('今天')).toBeInTheDocument();
  });

  it('marks the days without use so they can be told from a day with a little', () => {
    const { container } = render(<UsageChart report={WEEK} />);

    expect(bars(container).filter((bar) => bar.classList.contains('is-empty'))).toHaveLength(4);
  });

  it('puts a gridline of a neat number at every step of the scale', () => {
    const { container } = render(<UsageChart report={WEEK} />);

    const { ticks } = niceScale(12_000_000);
    const lines = [...container.querySelectorAll('.usage-chart__line span')];
    expect(lines.map((line) => line.textContent)).toEqual(ticks.map((tick) => tokens(tick)));
  });

  it('reads out the busiest day until a bar is looked at', async () => {
    const user = userEvent.setup();
    const { container } = render(<UsageChart report={WEEK} />);
    expect(readout()).toHaveTextContent('最高 12-18 周五 · 1,200 万');

    await user.hover(bars(container)[3] as Element);
    expect(readout()).toHaveTextContent('12-15 周二 · 没有用量');

    await user.hover(bars(container)[5] as Element);
    expect(readout()).toHaveTextContent('12-17 周四 · 910 万');

    await user.unhover(bars(container)[5] as Element);
    expect(readout()).toHaveTextContent('最高 12-18 周五 · 1,200 万');
  });

  it('draws today against the week it belongs to, and says so', () => {
    const { container } = render(<UsageChart report={reportOf({ period: 'today', overview: { daily_tokens: DAILY } })} />);

    expect(screen.getByRole('region', { name: '近 7 天每日用量' })).toBeInTheDocument();
    expect(bars(container)).toHaveLength(7);
  });

  it('draws a long history by the week, so every day is still counted', () => {
    const history = { '2026-08-03': 1_000_000, ...DAILY };
    const { container } = render(<UsageChart report={reportOf({ period: 'all', overview: { daily_tokens: history } })} />);

    expect(screen.getByRole('region', { name: '每周用量' })).toBeInTheDocument();
    expect(bars(container).length).toBeGreaterThan(7);
    expect(screen.getByText('本周')).toBeInTheDocument();
  });

  it('keeps its place when nothing was used, drawing the days bare and saying so', async () => {
    const user = userEvent.setup();
    const { container } = render(<UsageChart report={reportOf({ period: '7d' })} />);

    expect(screen.getByRole('region', { name: '每日用量' })).toBeInTheDocument();
    expect(bars(container)).toHaveLength(7);
    expect(container.querySelectorAll('.usage-chart__bars li.is-empty')).toHaveLength(7);
    expect(container.querySelector('.usage-chart__line')).toBeNull();
    expect(readout()).toHaveTextContent('这段时间没有用量');
    expect(screen.getAllByRole('button', { name: /没有用量/ })).toHaveLength(7);

    await user.hover(bars(container)[3] as HTMLElement);
    expect(readout()).toHaveTextContent('没有用量');
    expect(readout()).not.toHaveTextContent('这段时间');
  });

  it('lets the keyboard walk the bars with arrows, Home and End and reads each day out', async () => {
    const user = userEvent.setup();
    render(<UsageChart report={WEEK} />);
    const buttons = screen.getAllByRole('button');
    expect(buttons.map((button) => button.tabIndex)).toEqual([-1, -1, -1, -1, -1, -1, 0]);

    await user.tab();
    expect(buttons[6]).toHaveFocus();
    expect(readout()).toHaveTextContent('12-18 周五 · 1,200 万');

    await user.keyboard('{ArrowLeft}');
    expect(buttons[5]).toHaveFocus();
    expect(readout()).toHaveTextContent('12-17 周四 · 910 万');
    expect(buttons.map((button) => button.tabIndex)).toEqual([-1, -1, -1, -1, -1, 0, -1]);

    await user.keyboard('{Home}');
    expect(buttons[0]).toHaveFocus();
    expect(readout()).toHaveTextContent('12-12 周六 · 没有用量');

    await user.keyboard('{ArrowLeft}');
    expect(buttons[6]).toHaveFocus();
    expect(readout()).toHaveTextContent('12-18 周五 · 1,200 万');

    await user.keyboard('{End}');
    expect(buttons[6]).toHaveFocus();
    await user.tab();
    expect(buttons[6]).not.toHaveFocus();
    expect(readout()).toHaveTextContent('最高 12-18 周五 · 1,200 万');
  });
});
