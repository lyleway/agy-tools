/**
 * The activity heatmap of the usage panel: a cell for every day, a column for every week, the
 * busiest days brightest. Drawn by the same rules as the one `agy-core stats` prints.
 *
 * [INPUT]
 * - domain/calendar::dayNumber, isoOf, mondayOf (POS: 日历日期)
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageFormat::tokens (POS: 用量数字的写法)
 * [OUTPUT]
 * - HeatLevel / HeatCell / Heatmap: 一格、一档亮度与整张热力图
 * - levelOf: 一天按用量分到哪一档
 * - heatmapOf: 一份报告的近几周活跃度
 * [POS] 活跃度热力图的数据。周一到周日为一列，最后一列是本周、还没到的日子留空；亮度取用量的对数，
 *       一个特别忙的日子不会让其余日子都显得空。看的是整段历史，不随时间范围的选择而变。
 */

import { dayNumber, isoOf, mondayOf } from './calendar';
import type { UsageReport } from './usage';
import { tokens } from './usageFormat';

export type HeatLevel = 0 | 1 | 2 | 3 | 4;

export interface HeatCell {
  date: string;
  tokens: number;
  level: HeatLevel;
  title: string;
}

export interface Heatmap {
  /** `weeks[column][row]`, the row 0 being Monday; null for a day still to come. */
  weeks: (HeatCell | null)[][];
  /** Where each month's name goes: above the first week whose Monday is in that month. */
  months: { column: number; label: string }[];
}

/** From this share of the busiest day's logarithm up a day is this bright. */
const LEVEL_FLOORS: readonly (readonly [number, HeatLevel])[] = [
  [0.82, 4],
  [0.58, 3],
  [0.32, 2],
];
/** However short the history, this many weeks are drawn, and at most this many. */
const MIN_WEEKS = 12;
const MAX_WEEKS = 26;
/** A month's name needs this many columns to itself. */
const MONTH_COLUMNS = 3;

/** 0 for a day with no use, else 1 to 4 by how it compares with the busiest day `peak`. */
export function levelOf(dayTokens: number, peak: number): HeatLevel {
  if (dayTokens <= 0 || peak <= 0) return 0;
  const ratio = Math.log1p(dayTokens) / Math.log1p(peak);
  return LEVEL_FLOORS.find(([floor]) => ratio >= floor)?.[1] ?? 1;
}

function weeksShown(report: UsageReport, today: number): number {
  const first = Object.keys(report.overview.daily_tokens).reduce(
    (earliest, date) => Math.min(earliest, dayNumber(date)),
    today,
  );
  const history = (mondayOf(today) - mondayOf(first)) / 7 + 1;
  return Math.min(MAX_WEEKS, Math.max(MIN_WEEKS, history));
}

/**
 * The month names that fit: a later month wins a clash, so the name of a month the grid only just
 * touches goes. The last name may run past the right edge of the grid, which leaves room for it.
 */
function monthLabels(firstMonday: number, weeks: number): Heatmap['months'] {
  const all: Heatmap['months'] = [];
  let previous = 0;
  for (let column = 0; column < weeks; column += 1) {
    const month = Number(isoOf(firstMonday + column * 7).slice(5, 7));
    if (month !== previous) all.push({ column, label: `${month}月` });
    previous = month;
  }
  const kept: Heatmap['months'] = [];
  let limit = Infinity;
  for (const month of all.reverse()) {
    if (month.column + MONTH_COLUMNS <= limit) {
      kept.unshift(month);
      limit = month.column;
    }
  }
  return kept;
}

export function heatmapOf(report: UsageReport): Heatmap {
  const today = dayNumber(report.today);
  const daily = report.overview.daily_tokens;
  const weeks = weeksShown(report, today);
  const firstMonday = mondayOf(today) - (weeks - 1) * 7;

  let peak = 0;
  for (let day = firstMonday; day <= today; day += 1) peak = Math.max(peak, daily[isoOf(day)] ?? 0);

  const columns = Array.from({ length: weeks }, (_, column) =>
    Array.from({ length: 7 }, (_, row): HeatCell | null => {
      const day = firstMonday + column * 7 + row;
      if (day > today) return null;
      const date = isoOf(day);
      const used = daily[date] ?? 0;
      return {
        date,
        tokens: used,
        level: levelOf(used, peak),
        title: `${date} · ${used > 0 ? tokens(used) : '没有用量'}`,
      };
    }),
  );
  return { weeks: columns, months: monthLabels(firstMonday, weeks) };
}
