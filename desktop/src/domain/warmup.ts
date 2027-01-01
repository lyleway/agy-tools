/**
 * [INPUT]
 * - domain/format::resetPassed (POS: 文案格式化)
 * - domain/quota::bucketPct, familyKeys, familyOf (POS: 额度读取与自动选号)
 * - domain/types::Account, AccountsSnapshot, Family, WarmupState, WarmupStatus (POS: 领域类型)
 * [OUTPUT]
 * - WARMUP_LABELS / WARMUP_TONES / WARMUP_DETAILS: 预热状态的文案、语气与悬停说明
 * - warmupStateOf / warmupTitle: 读取某个账号家族当前应显示的预热状态与提示
 * - warmupNeedsRefresh: 是否有应立即触发自动刷新的待预热家族
 * [POS] 每周额度预热状态。把核心报告的预热状态读成界面文案，并在发现待预热或周限周期刚结束时
 *       请求立即自动刷新；只认核心记录的预热与周限周期，不把用户自己会话造成的额度变化当作预热。
 */

import { resetPassed } from './format';
import { bucketPct, familyKeys, familyOf } from './quota';
import type { Account, AccountsSnapshot, Family, WarmupState, WarmupStatus } from './types';

export const WARMUP_LABELS: Record<WarmupStatus, string> = {
  pending: '待预热',
  warming: '预热中',
  warmed: '已自动预热',
};

export const WARMUP_TONES: Record<WarmupStatus, 'warn' | 'info' | 'good'> = {
  pending: 'warn',
  warming: 'info',
  warmed: 'good',
};

export const WARMUP_DETAILS: Record<WarmupStatus, string> = {
  pending: '每周额度还没开始计时，即将自动预热',
  warming: '正在发送最简请求，启动每周额度倒计时',
  warmed: '每周额度已由后台自动预热，倒计时已经开始',
};

const FAMILY_ORDER: readonly Family[] = ['gemini', 'claude'];

/** Warmup state to show for a family at `nowMs`; null when there is nothing to say. */
export function warmupStateOf(
  account: Account,
  family: Family,
  nowMs: number,
): WarmupState | null {
  if (account.quota.state !== 'ok') return null;
  const state = account.warmup?.[family];
  if (state?.status === 'pending' || state?.status === 'warming') return state;
  const unused = isUnusedWeekly(account, family, nowMs);
  if (offersFamily(account, family) && unused) return { status: 'pending' };
  if (state?.status === 'warmed' && !unused) return state;
  return null;
}

export function warmupTitle(state: WarmupState, nowMs: number): string {
  if (state.status === 'pending' && state.retry_at !== undefined && state.retry_at * 1000 > nowMs) {
    return '每周额度还没开始计时；上次预热未成功，冷却结束后会自动重试';
  }
  return WARMUP_DETAILS[state.status];
}

/** Whether any account has a pending warmup that should trigger a refresh immediately. */
export function warmupNeedsRefresh(snapshot: AccountsSnapshot | null, nowMs: number): boolean {
  for (const account of snapshot?.accounts ?? []) {
    if (account.quota.state !== 'ok') continue;
    for (const family of FAMILY_ORDER) {
      const state = account.warmup?.[family];
      if (state?.status === 'pending') {
        if (state.retry_at === undefined || state.retry_at * 1000 <= nowMs) return true;
        continue;
      }
      if (state?.status === 'warming') continue;
      if (offersFamily(account, family) && isUnusedWeekly(account, family, nowMs)) return true;
    }
  }
  return false;
}

function offersFamily(account: Account, family: Family): boolean {
  const models = account.available_models;
  if (models === undefined || models.length === 0) return false;
  return models.some(
    (model) => familyOf(model.id) === family || familyOf(model.name) === family,
  );
}

function isUnusedWeekly(account: Account, family: Family, nowMs: number): boolean {
  if (account.quota.state !== 'ok') return false;
  const weekly = account.quota.buckets?.[familyKeys(family)[1]];
  if (weekly === undefined || weekly.pct < 0) return false;
  if (weekly.reset.trim() === '') return bucketPct(weekly, nowMs) === 100;
  return resetPassed(weekly.reset, nowMs);
}
