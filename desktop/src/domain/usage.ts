/**
 * The usage report as `agy-core stats --all-periods` gives it, and the names of its periods.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - UsagePeriod / USAGE_PERIODS / PERIOD_TAB / PERIOD_TITLE: 统计的时间范围及其在标签与标题里的叫法
 * - UsageAccountWindow / USAGE_ACCOUNT_WINDOWS / USAGE_ACCOUNT_WINDOW_LABEL: 账号滚动窗口与名称
 * - UsageQuotaWindowName: 实验性额度估算的三个窗口名（5h / week / month）
 * - UsageTotals / UsageModel / UsageAccountWindowTotals / UsageAccount / UsageQuotaWindow /
 *   UsageQuotaModel / UsageQuotaEstimate / UsageCost / UsageOverview / UsageCoverage /
 *   UsageReport / UsageReports: 核心报告里界面用到的部分
 * [POS] 用量报告的数据。核心一次给出今天、近 7 天、近 30 天、全部时间四份报告；界面只读其中用到的字段，
 *       日期都是核心所在机器的日历日。账号用量带近 5 小时、7 天、30 天与全部窗口，未归因的账号为空串。
 */

export type UsagePeriod = 'today' | '7d' | '30d' | 'all';

export type UsageAccountWindow = '5h' | '7d' | '30d' | 'all';

export const USAGE_ACCOUNT_WINDOWS: readonly UsageAccountWindow[] = ['5h', '7d', '30d', 'all'];

export const USAGE_ACCOUNT_WINDOW_LABEL: Record<UsageAccountWindow, string> = {
  '5h': '近 5 小时',
  '7d': '近 7 天',
  '30d': '近 30 天',
  all: '全部',
};

export const USAGE_PERIODS: readonly UsagePeriod[] = ['today', '7d', '30d', 'all'];

/** What each period is called on the switch. */
export const PERIOD_TAB: Record<UsagePeriod, string> = {
  today: '今天',
  '7d': '近 7 天',
  '30d': '近 30 天',
  all: '全部',
};

/** What each period is called when a title says whose numbers they are. */
export const PERIOD_TITLE: Record<UsagePeriod, string> = {
  today: '今天',
  '7d': '近 7 天',
  '30d': '近 30 天',
  all: '全部时间',
};

/** The numbers of a whole report, of one model or of everything ever used. */
export interface UsageTotals {
  requests: number;
  /** Read in fresh, not served from the cache. */
  input: number;
  /** Written by the model, thinking included. */
  output: number;
  cache_read: number;
  /** The part of `output` the model spent thinking. */
  thinking: number;
  /** `input + output + cache_read`. */
  tokens: number;
  /** The share of what was read that the cache served; null when nothing was read. */
  cache_hit: number | null;
  /** The averages over the requests that were timed; null when none was. */
  first_text_wait_seconds: number | null;
  tokens_per_second: number | null;
}

export interface UsageModel extends UsageTotals {
  /** The model's id; empty for a model agy gave no name. */
  id: string;
  label: string;
  /** Estimated dollars; null when the model has no price. */
  cost: number | null;
}

export interface UsageAccountWindowTotals extends UsageTotals {
  /** Estimated dollars; unpriced models add nothing. */
  cost: number;
}

export interface UsageAccount {
  /** Full e-mail, or empty for records written before attribution existed. */
  account: string;
  windows: Record<UsageAccountWindow, UsageAccountWindowTotals>;
}

export type UsageQuotaWindowName = '5h' | 'week' | 'month';

export interface UsageQuotaWindow {
  /** Model-specific weighted units allowed in this window (input + beta*output + gamma*cache). */
  units: number;
  units_low: number;
  units_high: number;
  /** Equivalent raw tokens from the model's history; null when it has no usage rows. */
  raw: number | null;
  raw_low: number | null;
  raw_high: number | null;
}

export interface UsageQuotaModel {
  id: string;
  label: string;
  /** Per-token weight relative to Gemini Neon (1.0). */
  weight: number;
  windows: Record<UsageQuotaWindowName, UsageQuotaWindow>;
}

export interface UsageQuotaEstimate {
  /** Always true: these are fitted local estimates, never an official quota. */
  experimental: boolean;
  plan: string;
  calibrated_at: string;
  samples: number;
  source: string;
  beta: number;
  gamma: number;
  models: UsageQuotaModel[];
  uncalibrated: string[];
}

export interface UsageCost {
  estimated: number;
  cache_saved: number;
  unpriced_requests: number;
  prices_source: string;
  prices_date: string;
  /** Names of the prices the user set that do not work. */
  custom_prices_ignored: string[];
}

/** What the whole history says, whichever period is looked at. */
export interface UsageOverview {
  everything: UsageTotals;
  active_days: number;
  current_streak: number;
  longest_streak: number;
  peak: { date: string; tokens: number } | null;
  /** Tokens of every day with use, by `YYYY-MM-DD`. */
  daily_tokens: Record<string, number>;
}

export interface UsageCoverage {
  databases: number;
  /** Conversations in a layout this version cannot read. */
  unrecognized: number;
  /** Records that could not be read. */
  damaged: number;
  /** Conversations not read up to date yet: the numbers are not complete. */
  pending: number;
}

export interface UsageReport {
  period: UsagePeriod;
  /** The core's calendar day, `YYYY-MM-DD`: the end of every window. */
  today: string;
  /** First day of the window; null for all time. */
  since: string | null;
  usage: UsageTotals;
  cost: UsageCost;
  /** Busiest first. */
  models: UsageModel[];
  /** Attributed accounts by all-time tokens first; the unattributed record (empty account) last. */
  accounts: UsageAccount[];
  /** Experimental per-account token-quota estimates; not an official quota. */
  quota_estimates: UsageQuotaEstimate;
  overview: UsageOverview;
  coverage: UsageCoverage;
}

export type UsageReports = Record<UsagePeriod, UsageReport>;
