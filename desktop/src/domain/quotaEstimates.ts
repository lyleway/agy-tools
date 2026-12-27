/**
 * How the usage panel reads the experimental per-account token-quota estimates.
 *
 * [INPUT]
 * - domain/usage::UsageQuotaEstimate, UsageQuotaWindow, UsageQuotaWindowName (POS: 用量报告的数据)
 * - domain/usageFormat::count, tokens (POS: 用量数字的写法)
 * [OUTPUT]
 * - QUOTA_WINDOW_NAMES / QUOTA_WINDOW_LABEL / QUOTA_WINDOW_HELP: 三个估算窗口及其口径
 * - quotaWindowValue / quotaWindowExact / quotaWindowDetail: 一个窗口的显示、精确值与悬停明细
 * - quotaWeight / quotaFormula / quotaSourceLabel: 模型权重、经验公式与校准来源文案
 * [POS] 额度估算的读法。所有数字都标明为实验性估算，换算基于模型已归因用量中的缓存与输出占比。
 */

import type {
  UsageQuotaEstimate,
  UsageQuotaWindow,
  UsageQuotaWindowName,
} from './usage';
import { count, tokens } from './usageFormat';

export const QUOTA_WINDOW_NAMES: readonly UsageQuotaWindowName[] = ['5h', 'week', 'month'];

export const QUOTA_WINDOW_LABEL: Record<UsageQuotaWindowName, string> = {
  '5h': '5 小时',
  week: '每周',
  month: '每月',
};

export const QUOTA_WINDOW_HELP: Record<UsageQuotaWindowName, string> = {
  '5h': '每账号 5 小时额度估算（实验性，非官方）',
  week: '每账号每周额度估算（实验性，非官方）',
  month: '按每周估算 × 30/7 外推的每月参考；agy 没有月度窗口',
};

function whole(value: number): number {
  return Math.max(0, Math.round(value));
}

/** The short raw-token equivalent, or a dash when the model has no usage rows to derive it from. */
export function quotaWindowValue(window: UsageQuotaWindow): string {
  return window.raw === null ? '—' : tokens(whole(window.raw));
}

export function quotaWindowExact(window: UsageQuotaWindow): string {
  if (window.raw === null) return '暂无该模型的归因用量样本，无法折算';
  const span =
    window.raw_low !== null && window.raw_high !== null
      ? `（范围 ${count(whole(window.raw_low))}–${count(whole(window.raw_high))} tokens）`
      : '';
  return `约 ${count(whole(window.raw))} tokens${span}`;
}

export function quotaWindowDetail(window: UsageQuotaWindow): string {
  const units = `加权额度 ${count(whole(window.units))}（${count(whole(window.units_low))}–${count(whole(window.units_high))}）`;
  if (window.raw === null) return `${units} · 暂无该模型的归因用量样本`;
  return `${units} · 按该模型已归因用量折算约 ${count(whole(window.raw))} tokens`;
}

export function quotaWeight(weight: number): string {
  return weight.toFixed(2);
}

export function quotaFormula(quota: UsageQuotaEstimate): string {
  const beta = String(Number(quota.beta.toFixed(4)));
  const gamma = String(Number(quota.gamma.toFixed(5)));
  return `W = 输入 + ${beta}×输出 + ${gamma}×缓存，再乘模型权重`;
}

export function quotaSourceLabel(quota: UsageQuotaEstimate): string {
  const base = quota.source === 'rolling' ? '滚动校准' : '内置校准';
  return `${base} · ${String(quota.samples)} 组样本（${quota.calibrated_at}）`;
}