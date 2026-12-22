/**
 * The bars of the usage panel's chart: which days a period draws, their tokens, and the
 * gridlines that frame them.
 *
 * [INPUT]
 * - domain/calendar::dayNumber, isoOf, mondayOf, weekdayOf (POS: 日历日期)
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageFormat::shortDate, tokens (POS: 用量数字的写法)
 * [OUTPUT]
 * - BarUnit / ChartBar / Chart: 图表的柱与整张图
 * - chartOf: 一份报告画哪些柱、多高、网格线在哪
 * - niceScale: 比最大值高一点的整齐刻度
 * [POS] 用量图表的数据。窗口只由报告自己的「今天」与起始日决定，不看浏览器的时钟；全部时间的柱加起来
 *       正好是那一份总量，历史太长时改按周画，仍然一天不漏。
 */

import { dayNumber, isoOf, mondayOf, weekdayOf } from './calendar';
import type { UsageReport } from './usage';
import { shortDate, tokens } from './usageFormat';

export type BarUnit = 'day' | 'week';

export interface ChartBar {
  /** First day the bar covers, `YYYY-MM-DD`. */
  start: string;
  /** Last day it covers: the same day for a day, the Sunday (or today) for a week. */
  end: string;
  tokens: number;
  /** Written under the bar; empty for a bar that goes without. */
  label: string;
  /** What the readout says while the bar is looked at. */
  title: string;
}

export interface Chart {
  unit: BarUnit;
  bars: ChartBar[];
  /** The value of the top gridline; no bar is taller. 0 when nothing was used. */
  top: number;
  /** The value of each gridline, the lowest first. */
  ticks: number[];
  /** Index of the busiest bar; -1 when nothing was used. */
  peak: number;
}

/** Today alone is drawn against the week it belongs to. */
const CONTEXT_DAYS = 7;
/** All time is drawn by the day up to this many days, by the week beyond. */
const DAILY_LIMIT = 60;
/** The most dates written under the bars. */
const MAX_LABELS = 7;
const WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
/** The steps a gridline may be apart, times a power of ten. */
const STEPS = [1, 2, 2.5, 5];
const MIN_LINES = 2;
const MAX_LINES = 4;

/**
 * The lowest top that is a neat multiple of a neat step and holds `max`: 4.04 亿 gets 5 亿 with
 * lines at 2.5 亿 and 5 亿. Fewer lines win a tie, to keep the chart quiet.
 */
export function niceScale(max: number): { top: number; ticks: number[] } {
  if (max <= 0) return { top: 0, ticks: [] };
  const magnitude = Math.max(0, Math.floor(Math.log10(max)));
  let best = { top: Infinity, step: 0, lines: 0 };
  for (const exponent of new Set([Math.max(0, magnitude - 1), magnitude])) {
    for (const base of STEPS) {
      const step = base * 10 ** exponent;
      for (let lines = MIN_LINES; lines <= MAX_LINES; lines += 1) {
        const top = step * lines;
        if (top >= max && (top < best.top || (top === best.top && lines < best.lines))) {
          best = { top, step, lines };
        }
      }
    }
  }
  const { step, lines } = best;
  return { top: best.top, ticks: Array.from({ length: lines }, (_, line) => step * (line + 1)) };
}

/** The first and last day a period draws. */
function windowOf(report: UsageReport): { first: number; last: number } {
  const last = dayNumber(report.today);
  if (report.period === 'today') return { first: last - (CONTEXT_DAYS - 1), last };
  if (report.period === 'all') {
    const first = Object.keys(report.overview.daily_tokens).reduce(
      (earliest, date) => Math.min(earliest, dayNumber(date)),
      last,
    );
    return { first, last };
  }
  return { first: report.since === null ? last : dayNumber(report.since), last };
}

interface Span {
  start: number;
  end: number;
  tokens: number;
}

/** Consecutive days, or Monday-to-Sunday weeks, from `first` to `last`, each with its tokens. */
function spansOf(first: number, last: number, unit: BarUnit, daily: Record<string, number>): Span[] {
  const length = unit === 'day' ? 1 : 7;
  const spans: Span[] = [];
  for (let start = unit === 'day' ? first : mondayOf(first); start <= last; start += length) {
    const end = Math.min(start + length - 1, last);
    let sum = 0;
    for (let day = Math.max(start, first); day <= end; day += 1) sum += daily[isoOf(day)] ?? 0;
    spans.push({ start, end, tokens: sum });
  }
  return spans;
}

export function chartOf(report: UsageReport): Chart {
  const { first, last } = windowOf(report);
  const unit: BarUnit = last - first + 1 > DAILY_LIMIT ? 'week' : 'day';
  const spans = spansOf(first, last, unit, report.overview.daily_tokens);
  const year = report.today.slice(0, 4);
  // A date of another year than today's keeps its year, or `12-15` could mean two Decembers.
  const dateText = (iso: string): string => (iso.startsWith(year) ? shortDate(iso) : iso);
  const stride = Math.ceil(spans.length / MAX_LABELS);

  const bars = spans.map((span, index): ChartBar => {
    const start = isoOf(span.start);
    const end = isoOf(span.end);
    const fromEnd = spans.length - 1 - index;
    const name =
      span.start === span.end
        ? `${dateText(start)} ${WEEKDAYS[weekdayOf(span.start)] ?? ''}`
        : `${dateText(start)} 至 ${dateText(end)}`;
    const present = unit === 'day' ? '今天' : '本周';
    return {
      start,
      end,
      tokens: span.tokens,
      label: fromEnd % stride !== 0 ? '' : fromEnd === 0 ? present : dateText(start),
      title: `${name} · ${span.tokens > 0 ? tokens(span.tokens) : '没有用量'}`,
    };
  });

  const max = bars.reduce((largest, bar) => Math.max(largest, bar.tokens), 0);
  const peak = max > 0 ? bars.findIndex((bar) => bar.tokens === max) : -1;
  return { unit, bars, peak, ...niceScale(max) };
}
