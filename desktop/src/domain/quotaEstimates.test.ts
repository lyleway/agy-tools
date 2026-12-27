import { describe, expect, it } from 'vitest';
import {
  QUOTA_WINDOW_HELP,
  QUOTA_WINDOW_LABEL,
  QUOTA_WINDOW_NAMES,
  quotaFormula,
  quotaSourceLabel,
  quotaWeight,
  quotaWindowDetail,
  quotaWindowExact,
  quotaWindowValue,
} from './quotaEstimates';
import type { UsageQuotaEstimate, UsageQuotaWindow } from './usage';

const windowOf = (changes: Partial<UsageQuotaWindow> = {}): UsageQuotaWindow => ({
  units: 9_655_969,
  units_low: 9_000_909,
  units_high: 10_583_507,
  raw: 67_312_415,
  raw_low: 62_759_339,
  raw_high: 73_787_983,
  ...changes,
});

const quota = (changes: Partial<UsageQuotaEstimate> = {}): UsageQuotaEstimate => ({
  experimental: true,
  plan: 'Google AI Pro',
  calibrated_at: '2026-12-27',
  samples: 8,
  source: 'built-in',
  beta: 5.8,
  gamma: 0.0375,
  models: [],
  uncalibrated: [],
  ...changes,
});

describe('quota estimate wording', () => {
  it('names the three windows and explains that the month is extrapolated', () => {
    expect(QUOTA_WINDOW_NAMES).toEqual(['5h', 'week', 'month']);
    expect(QUOTA_WINDOW_NAMES.map((name) => QUOTA_WINDOW_LABEL[name])).toEqual([
      '5 小时',
      '每周',
      '每月',
    ]);
    expect(QUOTA_WINDOW_HELP.month).toContain('没有月度窗口');
    expect(QUOTA_WINDOW_HELP['5h']).toContain('非官方');
  });

  it('writes the short raw value, exact range and weighted detail, and a dash without samples', () => {
    expect(quotaWindowValue(windowOf())).toBe('6,731 万');
    expect(quotaWindowExact(windowOf())).toBe(
      '约 67,312,415 tokens（范围 62,759,339–73,787,983 tokens）',
    );
    expect(quotaWindowDetail(windowOf())).toBe(
      '加权额度 9,655,969（9,000,909–10,583,507） · 按该模型已归因用量折算约 67,312,415 tokens',
    );

    const missing = windowOf({ raw: null, raw_low: null, raw_high: null });
    expect(quotaWindowValue(missing)).toBe('—');
    expect(quotaWindowExact(missing)).toBe('暂无该模型的归因用量样本，无法折算');
    expect(quotaWindowDetail(missing)).toBe('加权额度 9,655,969（9,000,909–10,583,507） · 暂无该模型的归因用量样本');
  });

  it('shows the model weight, the fitted formula and whether the calibration is built-in or rolling', () => {
    expect(quotaWeight(0.49)).toBe('0.49');
    expect(quotaFormula(quota())).toBe('W = 输入 + 5.8×输出 + 0.0375×缓存，再乘模型权重');
    expect(quotaSourceLabel(quota())).toBe('内置校准 · 8 组样本（2026-12-27）');
    expect(quotaSourceLabel(quota({ source: 'rolling', samples: 12 }))).toBe(
      '滚动校准 · 12 组样本（2026-12-27）',
    );
  });
});