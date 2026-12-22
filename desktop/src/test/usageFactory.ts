/**
 * Usage reports built from the few numbers a test cares about.
 *
 * [INPUT]
 * - domain/calendar::dayNumber, isoOf (POS: 日历日期)
 * - domain/usage::USAGE_PERIODS, UsageCost, UsageCoverage, UsageModel, UsageOverview, UsagePeriod,
 *   UsageReport, UsageReports, UsageTotals (POS: 用量报告的数据)
 * [OUTPUT]
 * - totals / modelOf / reportOf / reportsOf / busyReports: 造出完整的用量数字、模型、一份报告、四份报告与一段像样的历史
 * [POS] 用量测试的造数。只写测试关心的几个数，其余补上合理的默认值；日期固定，不依赖当天的时钟。
 */

import { dayNumber, isoOf } from '../domain/calendar';
import { USAGE_PERIODS } from '../domain/usage';
import type {
  UsageCost,
  UsageCoverage,
  UsageModel,
  UsageOverview,
  UsagePeriod,
  UsageReport,
  UsageReports,
  UsageTotals,
} from '../domain/usage';

export const TODAY = '2026-12-18';

export function totals(partial: Partial<UsageTotals> = {}): UsageTotals {
  const input = partial.input ?? 0;
  const output = partial.output ?? 0;
  const cacheRead = partial.cache_read ?? 0;
  return {
    requests: 0,
    input,
    output,
    cache_read: cacheRead,
    thinking: 0,
    tokens: input + output + cacheRead,
    cache_hit: null,
    first_text_wait_seconds: null,
    tokens_per_second: null,
    ...partial,
  };
}

export function modelOf(label: string, partial: Partial<UsageModel> = {}): UsageModel {
  return {
    ...totals({ requests: 1, input: 100, ...partial }),
    id: label.toLowerCase().replaceAll(' ', '-'),
    label,
    cost: null,
    ...partial,
  };
}

export interface ReportOptions {
  period?: UsagePeriod;
  today?: string;
  usage?: Partial<UsageTotals>;
  models?: UsageModel[];
  cost?: Partial<UsageCost>;
  coverage?: Partial<UsageCoverage>;
  overview?: Partial<UsageOverview>;
}

const DAYS_BACK: Record<UsagePeriod, number | null> = { today: 0, '7d': 6, '30d': 29, all: null };

export function reportOf(options: ReportOptions = {}): UsageReport {
  const period = options.period ?? '7d';
  const today = options.today ?? TODAY;
  const back = DAYS_BACK[period];
  return {
    period,
    today,
    since: back === null ? null : isoOf(dayNumber(today) - back),
    usage: totals({ requests: 10, input: 1000, ...options.usage }),
    cost: {
      estimated: 0,
      cache_saved: 0,
      unpriced_requests: 0,
      prices_source: 'models.dev',
      prices_date: '2026-12-01',
      custom_prices_ignored: [],
      ...options.cost,
    },
    models: options.models ?? [],
    overview: {
      everything: totals({ requests: 100 }),
      active_days: 0,
      current_streak: 0,
      longest_streak: 0,
      peak: null,
      daily_tokens: {},
      ...options.overview,
    },
    coverage: { databases: 1, unrecognized: 0, damaged: 0, pending: 0, ...options.coverage },
  };
}

/** The four periods of one reading: they share the options, each with its own window. */
export function reportsOf(options: Omit<ReportOptions, 'period'> = {}): UsageReports {
  const [today, week, month, all] = USAGE_PERIODS.map((period) => reportOf({ ...options, period }));
  if (!today || !week || !month || !all) throw new Error('a report is missing');
  return { today, '7d': week, '30d': month, all };
}

/** Three days of use by three models, the way a real history looks; every period shows the same. */
export function busyReports(): UsageReports {
  return reportsOf({
    usage: {
      requests: 680,
      input: 1_000_000,
      output: 100_000,
      cache_read: 24_000_000,
      thinking: 20_000,
      cache_hit: 0.96,
      first_text_wait_seconds: 4.4,
      tokens_per_second: 65,
    },
    models: [
      modelOf('Gemini 4 Neon', { requests: 400, tokens: 15_000_000 }),
      modelOf('Gemini 4 Carbon', { requests: 200, tokens: 6_000_000 }),
      modelOf('Claude Sonnet 5.5', { requests: 80, tokens: 4_100_000 }),
    ],
    cost: { estimated: 84.79, cache_saved: 274.79 },
    overview: {
      everything: totals({ requests: 11_086, input: 5_000_000, output: 500_000, cache_read: 90_000_000 }),
      active_days: 3,
      current_streak: 3,
      longest_streak: 3,
      peak: { date: '2026-12-18', tokens: 12_000_000 },
      daily_tokens: { '2026-12-16': 4_000_000, '2026-12-17': 9_100_000, '2026-12-18': 12_000_000 },
    },
  });
}
