import { describe, expect, it } from 'vitest';
import { reportOf } from '../test/usageFactory';
import { dayNumber, weekdayOf } from './calendar';
import { heatmapOf, levelOf } from './usageHeatmap';

// Friday 2026-12-18 is today.
function heat(daily: Record<string, number>, today = '2026-12-18') {
  return heatmapOf(reportOf({ today, overview: { daily_tokens: daily } }));
}

describe('levelOf', () => {
  it('gives no use no brightness, and a day as bright as the busiest the most', () => {
    expect(levelOf(0, 100)).toBe(0);
    expect(levelOf(5, 0)).toBe(0);
    expect(levelOf(100_000_000, 100_000_000)).toBe(4);
    expect(levelOf(5, 3)).toBe(4);
  });

  it('follows the logarithm, as the terminal heatmap does', () => {
    // The levels `agylib/stats_heatmap.level_of` gives for the same days.
    const peak = 100_000_000;
    expect(levelOf(60_000_000, peak)).toBe(4);
    expect(levelOf(1_000_000, peak)).toBe(3);
    expect(levelOf(10_000, peak)).toBe(2);
    expect(levelOf(10, peak)).toBe(1);
  });
});

describe('heatmapOf', () => {
  it('draws at least twelve weeks however short the history, the last one being this week', () => {
    const map = heat({ '2026-12-16': 500 });
    expect(map.weeks).toHaveLength(12);
    const last = map.weeks.at(-1);
    expect(last?.map((cell) => cell?.date ?? null)).toEqual([
      '2026-12-14',
      '2026-12-15',
      '2026-12-16',
      '2026-12-17',
      '2026-12-18',
      null,
      null,
    ]);
    expect(map.weeks[0]?.[0]?.date).toBe('2026-09-28');
  });

  it('draws a longer history in as many weeks as it needs, up to half a year', () => {
    expect(heat({ '2026-09-10': 1 }).weeks).toHaveLength(15);
    expect(heat({ '2025-01-02': 1 }).weeks).toHaveLength(26);
  });

  it('starts every column on a Monday and leaves days to come empty', () => {
    const map = heat({ '2026-09-10': 1 });
    const mondays = map.weeks.map((week) => {
      const first = week[0];
      return first ? weekdayOf(dayNumber(first.date)) : -1;
    });
    expect(new Set(mondays)).toEqual(new Set([0]));
    const flat = map.weeks.flat();
    expect(flat.filter((cell) => cell === null)).toHaveLength(2);
    expect(flat.filter((cell) => cell !== null)).toHaveLength(15 * 7 - 2);
  });

  it('brightens each day by the busiest day shown', () => {
    const map = heat({
      '2026-12-14': 100_000_000,
      '2026-12-15': 1_000_000,
      '2026-12-16': 10_000,
      '2026-12-17': 10,
    });
    const week = map.weeks.at(-1);
    expect(week?.map((cell) => cell?.level)).toEqual([4, 3, 2, 1, 0, undefined, undefined]);
    expect(week?.[0]?.title).toBe('2026-12-14 · 1 亿');
    expect(week?.[4]?.title).toBe('2026-12-18 · 没有用量');
  });

  it('leaves a day older than the grid out of the brightness', () => {
    const map = heat({ '2025-01-02': 900_000_000_000, '2026-12-14': 50 });
    expect(map.weeks.at(-1)?.[0]?.level).toBe(4);
  });

  it('names the months above the week they start in, dropping a name that has no room', () => {
    const labels = heat({ '2026-09-10': 1 }).months;
    expect(labels).toEqual([
      { column: 0, label: '9月' },
      { column: 4, label: '10月' },
      { column: 8, label: '11月' },
      { column: 13, label: '12月' },
    ]);
    // Twelve weeks start on 09-28 and 10-05 is the next column: September has no room.
    expect(heat({ '2026-12-16': 1 }).months).toEqual([
      { column: 1, label: '10月' },
      { column: 5, label: '11月' },
      { column: 10, label: '12月' },
    ]);
  });
});
