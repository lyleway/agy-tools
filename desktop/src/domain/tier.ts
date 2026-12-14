/**
 * Subscription tier classification and display label for an account.
 *
 * [INPUT]
 * - domain/types::TierInfo (POS: 领域类型)
 * [OUTPUT]
 * - tierMark / TierMark / TierKind: 会员类型判定与显示文案
 * [POS] 会员类型。根据 agy 报告的订阅名称识别 Ultra / Pro / Plus / Free 订阅等级。
 */

import type { TierInfo } from './types';

export type TierKind = 'ultra' | 'pro' | 'plus' | 'free';

export interface TierMark {
  kind: TierKind;
  label: string;
}

// The names agy gives the free plan.
const FREE_PLAN_NAMES: ReadonlySet<string> = new Set(['Antigravity', 'Antigravity Starter Quota']);

export function tierMark(tier: TierInfo | undefined): TierMark | null {
  if (tier === undefined) return null;
  const combined = `${tier.id} ${tier.name}`.toLowerCase();
  if (combined.trim() === '') return null;
  if (combined.includes('ultra')) return { kind: 'ultra', label: 'Ultra' };
  if (combined.includes('pro')) return { kind: 'pro', label: 'Pro' };
  if (combined.includes('plus')) return { kind: 'plus', label: 'Plus' };
  if (tier.id === 'free-tier' || tier.id === 'standard-tier' || FREE_PLAN_NAMES.has(tier.name)) {
    return { kind: 'free', label: 'Free' };
  }
  return { kind: 'free', label: tier.name || tier.id };
}
