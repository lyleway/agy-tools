import { describe, expect, it } from 'vitest';
import { reportOf } from '../test/usageFactory';
import { chartOf, niceScale } from './usageChart';

// Friday 2026-12-18 is today; the 14th is a Monday.
const DAILY = {
  '2026-12-11': 777,
  '2026-12-12': 100,
  '2026-12-14': 2_000_000,
  '2026-12-16': 120_000_000,
  '2026-12-18': 5_000,
};

function chart(period: 'today' | '7d' | '30d' | 'all', daily: Record<string, number> = DAILY) {
  return chartOf(reportOf({ period, overview: { daily_tokens: daily } }));
}

describe('niceScale', () => {
  it('finds a neat top above the largest bar', () => {
    expect(niceScale(404_000_000)).toEqual({ top: 500_000_000, ticks: [250_000_000, 500_000_000] });
    expect(niceScale(120_000_000)).toEqual({
      top: 150_000_000,
      ticks: [50_000_000, 100_000_000, 150_000_000],
    });
    expect(niceScale(3_300_000)).toEqual({ top: 4_000_000, ticks: [2_000_000, 4_000_000] });
    expect(niceScale(990_000_000)).toEqual({
      top: 1_000_000_000,
      ticks: [500_000_000, 1_000_000_000],
    });
  });

  it('keeps a bar that is exactly a top under it and lifts one a hair above', () => {
    expect(niceScale(500_000_000).top).toBe(500_000_000);
    expect(niceScale(500_000_001)).toEqual({
      top: 600_000_000,
      ticks: [200_000_000, 400_000_000, 600_000_000],
    });
  });

  it('has no lines when nothing was used and whole numbers for a handful of tokens', () => {
    expect(niceScale(0)).toEqual({ top: 0, ticks: [] });
    expect(niceScale(1)).toEqual({ top: 2, ticks: [1, 2] });
  });

  it('never leaves the tallest bar under two thirds of the chart', () => {
    for (let max = 10; max < 200_000; max += 37) {
      const { top, ticks } = niceScale(max);
      expect(top).toBeGreaterThanOrEqual(max);
      expect(top).toBeLessThanOrEqual(max * 1.5);
      expect(ticks.at(-1)).toBe(top);
    }
  });
});

describe('the days a period draws', () => {
  it('draws a week as seven days ending today, from the report and not from the clock', () => {
    const week = chart('7d');
    expect(week.unit).toBe('day');
    expect(week.bars.map((bar) => bar.start)).toEqual([
      '2026-12-12',
      '2026-12-13',
      '2026-12-14',
      '2026-12-15',
      '2026-12-16',
      '2026-12-17',
      '2026-12-18',
    ]);
    expect(week.bars.map((bar) => bar.tokens)).toEqual([
      100, 0, 2_000_000, 0, 120_000_000, 0, 5_000,
    ]);
  });

  it('leaves out the days before the period starts', () => {
    expect(chart('7d').bars.reduce((sum, bar) => sum + bar.tokens, 0)).toBe(122_005_100);
  });

  it('draws today against the week it belongs to', () => {
    const today = chart('today');
    expect(today.bars).toHaveLength(7);
    expect(today.bars.at(-1)).toMatchObject({ start: '2026-12-18', tokens: 5_000 });
  });

  it('draws thirty days with every fifth date written and today named', () => {
    const month = chart('30d');
    expect(month.bars).toHaveLength(30);
    expect(month.bars[0]?.start).toBe('2026-11-19');
    expect(month.bars.filter((bar) => bar.label !== '').map((bar) => bar.label)).toEqual([
      '11-23',
      '11-28',
      '12-03',
      '12-08',
      '12-13',
      '今天',
    ]);
  });

  it('writes the date under every bar of a week and says today for the last', () => {
    expect(chart('7d').bars.map((bar) => bar.label)).toEqual([
      '12-12',
      '12-13',
      '12-14',
      '12-15',
      '12-16',
      '12-17',
      '今天',
    ]);
  });

  it('draws all time by the day from the first day of use while that is short', () => {
    const all = chart('all');
    expect(all.unit).toBe('day');
    expect(all.bars[0]?.start).toBe('2026-12-11');
    expect(all.bars).toHaveLength(8);
    expect(all.bars.reduce((sum, bar) => sum + bar.tokens, 0)).toBe(122_005_877);
  });

  it('draws a long history by the week, every day still counted once', () => {
    const daily: Record<string, number> = { '2026-09-10': 1_000, '2026-09-13': 20 };
    for (let day = 1; day <= 18; day += 1) {
      daily[`2026-12-${String(day).padStart(2, '0')}`] = day * 100;
    }
    const all = chart('all', daily);
    expect(all.unit).toBe('week');
    expect(all.bars).toHaveLength(15);
    expect(all.bars[0]).toMatchObject({ start: '2026-09-07', end: '2026-09-13', tokens: 1_020 });
    expect(all.bars.at(-1)).toMatchObject({ start: '2026-12-14', end: '2026-12-18', label: '本周' });
    expect(all.bars.reduce((sum, bar) => sum + bar.tokens, 0)).toBe(
      Object.values(daily).reduce((sum, tokens) => sum + tokens, 0),
    );
    expect(all.bars[0]?.title).toBe('09-07 至 09-13 · 1,020');
    expect(all.bars.at(-1)?.title).toBe('12-14 至 12-18 · 8,000');
  });

  it('names a week of one day as that day', () => {
    const daily = { '2026-09-10': 5, '2026-12-14': 9 };
    const monday = chartOf(
      reportOf({ period: 'all', today: '2026-12-14', overview: { daily_tokens: daily } }),
    );
    expect(monday.bars.at(-1)?.title).toBe('12-14 周一 · 9');
  });

  it('keeps the year of a day that is not in this year', () => {
    const daily = { '2026-12-30': 4_000, '2027-01-03': 9_000 };
    const turn = chartOf(
      reportOf({ period: '7d', today: '2027-01-03', overview: { daily_tokens: daily } }),
    );
    expect(turn.bars[0]).toMatchObject({ start: '2026-12-28', label: '2026-12-28' });
    expect(turn.bars[2]?.title).toBe('2026-12-30 周三 · 4,000');
    expect(turn.bars.at(-1)?.title).toBe('01-03 周日 · 9,000');
  });

  it('says what a day with no use is, and a bar is not taller than the top line', () => {
    const week = chart('7d');
    expect(week.bars[1]?.title).toBe('12-13 周日 · 没有用量');
    expect(week.bars[4]?.title).toBe('12-16 周三 · 1.2 亿');
    expect(week.peak).toBe(4);
    expect(week.top).toBe(150_000_000);
    expect(Math.max(...week.bars.map((bar) => bar.tokens))).toBeLessThanOrEqual(week.top);
  });

  it('has no peak and no lines when nothing was used, and one bar for no history at all', () => {
    const quiet = chart('7d', {});
    expect(quiet).toMatchObject({ peak: -1, top: 0, ticks: [] });
    const nothing = chart('all', {});
    expect(nothing.bars).toHaveLength(1);
    expect(nothing.bars[0]).toMatchObject({ start: '2026-12-18', tokens: 0, label: '今天' });
  });
});
