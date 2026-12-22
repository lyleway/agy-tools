/**
 * The models of a usage report as the rows the panel lists: the busiest few, the rest as one.
 *
 * [INPUT]
 * - domain/usage::UsageModel, UsageReport (POS: 用量报告的数据)
 * - domain/usageFormat::count, money, percent, seconds, speed (POS: 用量数字的写法)
 * [OUTPUT]
 * - ModelFamily / ModelRow: 一行模型及其所属系列
 * - familyOf: 模型属于哪个系列（决定颜色）
 * - modelRows: 最忙的几个模型各一行，其余合为一行
 * [POS] 用量报告里的模型列表。每行带占本时段用量的份额，和只在悬停时给出的明细；一个模型都不丢，
 *       排不下的合并成「其余 N 个模型」，总和仍是全部。
 */

import type { UsageModel, UsageReport } from './usage';
import { count, money, percent, seconds, speed } from './usageFormat';

export type ModelFamily = 'gemini' | 'claude' | 'other';

export interface ModelRow {
  label: string;
  family: ModelFamily;
  tokens: number;
  /** Of the period's tokens, 0 to 1. */
  share: number;
  /** What a hover says about the row. */
  detail: string;
}

/** Rows listed before the rest are merged into one. */
const LISTED_MODELS = 5;

export function familyOf(model: Pick<UsageModel, 'id' | 'label'>): ModelFamily {
  const name = `${model.id} ${model.label}`.toLowerCase();
  if (name.includes('gemini')) return 'gemini';
  if (name.includes('claude')) return 'claude';
  return 'other';
}

function detailOf(model: UsageModel): string {
  const parts = [`${count(model.requests)} 次请求`];
  if (model.cache_hit !== null) parts.push(`命中缓存 ${percent(model.cache_hit)}`);
  if (model.first_text_wait_seconds !== null) {
    parts.push(`平均响应 ${seconds(model.first_text_wait_seconds)}`);
  }
  if (model.tokens_per_second !== null) parts.push(`生成速度 ${speed(model.tokens_per_second)} tokens/秒`);
  if (model.cost !== null && model.cost > 0) parts.push(`估算 ${money(model.cost)}`);
  return parts.join(' · ');
}

function shareOf(tokens: number, total: number): number {
  return total > 0 ? tokens / total : 0;
}

export function modelRows(report: UsageReport): ModelRow[] {
  const total = report.usage.tokens;
  const listed = report.models.slice(0, LISTED_MODELS).map(
    (model): ModelRow => ({
      label: model.label,
      family: familyOf(model),
      tokens: model.tokens,
      share: shareOf(model.tokens, total),
      detail: detailOf(model),
    }),
  );
  const rest = report.models.slice(LISTED_MODELS);
  if (rest.length === 0) return listed;
  const tokens = rest.reduce((sum, model) => sum + model.tokens, 0);
  const requests = rest.reduce((sum, model) => sum + model.requests, 0);
  listed.push({
    label: `其余 ${count(rest.length)} 个模型`,
    family: 'other',
    tokens,
    share: shareOf(tokens, total),
    detail: `${count(requests)} 次请求`,
  });
  return listed;
}
