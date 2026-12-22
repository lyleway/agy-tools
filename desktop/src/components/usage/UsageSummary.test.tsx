import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { reportOf } from '../../test/usageFactory';
import { UsageSummary } from './UsageSummary';

const BUSY = reportOf({
  usage: {
    requests: 680,
    input: 9_983_000,
    output: 995_000,
    cache_read: 247_000_000,
    thinking: 300_000,
    cache_hit: 0.96,
    first_text_wait_seconds: 4.4,
    tokens_per_second: 65,
  },
});

const indicator = (label: string) => screen.getByText(label).nextElementSibling;

describe('the total', () => {
  it('writes the total with its unit, and the exact count on hover', () => {
    render(<UsageSummary report={BUSY} />);

    const total = screen.getByTitle('257,978,000 tokens');
    expect(total).toHaveTextContent('2.58亿tokens');
  });

  it('names the period and the days it covers', () => {
    render(<UsageSummary report={BUSY} />);

    expect(screen.getByText('近 7 天')).toBeInTheDocument();
    expect(screen.getByText('12-12 至 12-18')).toBeInTheDocument();
  });

  it('names a day without a range, and all time without one either', () => {
    const { rerender } = render(<UsageSummary report={reportOf({ period: 'today' })} />);
    expect(screen.queryByText(/至/)).toBeNull();

    rerender(<UsageSummary report={reportOf({ period: 'all' })} />);
    expect(screen.getByText('全部时间')).toBeInTheDocument();
    expect(screen.queryByText(/至/)).toBeNull();
  });

  it('shows what the tokens are made of, in plain words with the numbers', () => {
    render(<UsageSummary report={BUSY} />);

    const legend = screen.getByRole('list');
    expect(within(legend).getByText('新读入').parentElement).toHaveTextContent('998.3 万');
    expect(within(legend).getByText('生成').parentElement).toHaveTextContent('99.5 万');
    expect(within(legend).getByText('复用缓存').parentElement).toHaveTextContent('2.47 亿');
    expect(screen.getByRole('img', { name: /^构成：新读入 998.3 万，生成 99.5 万，复用缓存 2.47 亿$/ })).toBeInTheDocument();
  });

  it('explains each part on hover, the thinking inside what was written', () => {
    render(<UsageSummary report={BUSY} />);

    expect(screen.getByText('生成').parentElement).toHaveAttribute(
      'title',
      '模型写出来的内容，其中思考过程 30 万',
    );
    expect(screen.getByText('复用缓存').parentElement).toHaveAttribute(
      'title',
      '命中缓存、不用重新读取的内容',
    );
  });

  it('draws no segment for a part that is zero, but still lists it', () => {
    const { container } = render(
      <UsageSummary report={reportOf({ usage: { requests: 3, input: 500, output: 100, cache_read: 0 } })} />,
    );

    expect(container.querySelectorAll('.usage-bar__part')).toHaveLength(2);
    expect(screen.getByText('复用缓存').parentElement).toHaveTextContent('0');
  });
});

describe('the indicators', () => {
  it('give the requests, the cache hits, the wait and the speed', () => {
    render(<UsageSummary report={BUSY} />);

    expect(indicator('请求次数')).toHaveTextContent('680次');
    expect(indicator('命中缓存')).toHaveTextContent('96%');
    expect(indicator('平均响应')).toHaveTextContent('4.4 秒');
    expect(indicator('生成速度')).toHaveTextContent('65tokens/秒');
  });

  it('write a dash, and no unit, for a number there is nothing to work out from', () => {
    render(
      <UsageSummary
        report={reportOf({ usage: { requests: 2, input: 10, cache_hit: null, tokens_per_second: null } })}
      />,
    );

    expect(indicator('命中缓存')).toHaveTextContent(/^—$/);
    expect(indicator('生成速度')).toHaveTextContent(/^—$/);
  });

  it('explain themselves on hover', () => {
    render(<UsageSummary report={BUSY} />);

    expect(screen.getByText('平均响应').parentElement).toHaveAttribute(
      'title',
      '从发出请求到模型写出第一个字的平均等待',
    );
  });
});

describe('a period without use', () => {
  it('says so in one line instead of a row of dashes', () => {
    render(<UsageSummary report={reportOf({ period: 'today', usage: { requests: 0 } })} />);

    expect(screen.getByRole('region', { name: '今天的用量' })).toHaveTextContent('没有用量记录');
    expect(screen.queryByText('请求次数')).toBeNull();
    expect(screen.queryByText('tokens')).toBeNull();
  });
});
