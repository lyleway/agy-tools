import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { busyReports, modelOf, reportOf } from '../../test/usageFactory';
import { UsageHeatmap } from './UsageHeatmap';
import { UsageModels } from './UsageModels';
import { UsageNotes } from './UsageNotes';

const WEEK = busyReports()['7d'];

describe('the model list', () => {
  const report = reportOf({
    usage: { requests: 9, input: 1_000 },
    models: [
      modelOf('Gemini 4 Neon', { requests: 5, tokens: 600 }),
      modelOf('Claude Sonnet 5.5', { requests: 3, tokens: 399 }),
      modelOf('Tiny', { requests: 1, tokens: 1 }),
    ],
  });

  it('lists each model with its tokens and its share of the period, the busiest first', () => {
    render(<UsageModels report={report} />);

    const rows = screen.getAllByRole('listitem');
    expect(rows.map((row) => row.textContent)).toEqual([
      'Gemini 4 Neon60060%',
      'Claude Sonnet 5.539940%',
      'Tiny1<1%',
    ]);
  });

  it('keeps a share too small to round to 1% visible', () => {
    render(<UsageModels report={report} />);

    expect(screen.getByText('<1%')).toBeInTheDocument();
  });

  it('says what a model did on hover, its name included for a name that is cut short', () => {
    render(<UsageModels report={report} />);

    expect(screen.getByText('Gemini 4 Neon').closest('li')).toHaveAttribute('title', 'Gemini 4 Neon：5 次请求');
  });

  it('gathers the models beyond the busiest few into one row', () => {
    const many = reportOf({
      usage: { requests: 70, input: 7_000 },
      models: Array.from({ length: 7 }, (_, index) =>
        modelOf(`Model ${String(index + 1)}`, { requests: 10, tokens: 1_000 - index }),
      ),
    });

    render(<UsageModels report={many} />);

    const rows = screen.getAllByRole('listitem');
    expect(rows).toHaveLength(6);
    expect(within(rows[5] as HTMLElement).getByText('其余 2 个模型')).toBeInTheDocument();
  });

  it('keeps its place for a period in which no model was used, and says so', () => {
    const { container } = render(<UsageModels report={reportOf({ models: [] })} />);

    expect(screen.getByRole('region', { name: '模型' })).toBeInTheDocument();
    expect(screen.getByText('这段时间没有用过模型')).toBeInTheDocument();
    expect(container.querySelector('.usage-models__list')).toBeNull();
  });
});

describe('the heatmap', () => {
  it('covers at least a quarter of a year, one cell per day', () => {
    const { container } = render(<UsageHeatmap report={WEEK} />);

    expect(screen.getByRole('region', { name: '近 12 周活跃度' })).toBeInTheDocument();
    const cells = screen.getByRole('img', { name: '近 12 周活跃度，每格一天' });
    expect(cells.querySelectorAll('.usage-heat__cell')).toHaveLength(84);
    // Friday is today: the Saturday and Sunday after it are still to come.
    expect(cells.querySelectorAll('.is-later')).toHaveLength(2);
    expect(container.querySelectorAll('.usage-heat__legend .usage-heat__cell')).toHaveLength(5);
  });

  it('makes the busiest day the brightest and an unused day the dimmest, each readable on hover', () => {
    render(<UsageHeatmap report={WEEK} />);

    expect(screen.getByTitle('2026-12-18 · 1,200 万')).toHaveClass('level-4');
    expect(screen.getByTitle('2026-12-15 · 没有用量')).toHaveClass('level-0');
  });

  it('names the months above the weeks', () => {
    const { container } = render(<UsageHeatmap report={WEEK} />);

    const months = [...container.querySelectorAll('.usage-heat__months span')].map((month) => month.textContent);
    expect(months).toEqual(['10月', '11月', '12月']);
  });

  it('gives the facts of the whole history', () => {
    render(<UsageHeatmap report={WEEK} />);

    expect(screen.getByText('累计活跃').nextSibling).toHaveTextContent('3 天');
    expect(screen.getByText('连续使用').nextSibling).toHaveTextContent('3 天');
    expect(screen.getByText('最长连续').nextSibling).toHaveTextContent('3 天');
    expect(screen.getByText('最忙一天').nextSibling).toHaveTextContent('12-18 · 1,200 万');
  });

  it('leaves out the busiest day when there has been none', () => {
    render(<UsageHeatmap report={reportOf()} />);

    expect(screen.queryByText('最忙一天')).toBeNull();
  });
});

describe('the notes', () => {
  it('say where the numbers come from, and nothing else when nothing is left out', () => {
    render(<UsageNotes report={WEEK} />);

    expect(screen.queryByRole('list')).toBeNull();
    expect(screen.getByText('只读取 agy 和 agy管家 保存在这台 Mac 上的用量与账号记录，不看对话内容，也不联网。')).toBeInTheDocument();
  });

  it('say what the numbers leave out, one line each', () => {
    render(
      <UsageNotes
        report={reportOf({
          coverage: { unrecognized: 2, damaged: 5 },
          cost: { unpriced_requests: 4 },
        })}
      />,
    );

    const lines = within(screen.getByRole('list')).getAllByRole('listitem');
    expect(lines.map((line) => line.textContent)).toEqual([
      '有 2 个对话的记录格式认不出来，没有统计在内',
      '有 5 条记录读不懂，没有统计在内',
      '有 4 次请求的模型没有价格，没有计入费用',
    ]);
  });
});
