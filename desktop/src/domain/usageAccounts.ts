/**
 * How the usage panel reads each account row and its four fixed token windows.
 *
 * [INPUT]
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/types::Account (POS: 领域类型)
 * - domain/usage::UsageAccountWindow, UsageAccountWindowTotals (POS: 用量报告的数据)
 * - domain/usageFormat::count, money, percent, seconds, speed, tokens (POS: 用量数字的写法)
 * [OUTPUT]
 * - UNATTRIBUTED_LABEL / ACCOUNT_WINDOW_HELP: 未归因的名称与四个窗口的口径说明
 * - accountLabel / accountTitle: 账号在表里的名称与悬停说明
 * - windowValue / windowExact / windowDetail: 一个窗口的显示、精确数字与悬停明细
 * [POS] 账号用量的读法。账号名用别名或邮箱前缀；旧记录没有账号，单列为「未归因」。
 */

import { localPart } from './format';
import type { Account } from './types';
import type { UsageAccountWindow, UsageAccountWindowTotals } from './usage';
import { count, money, percent, seconds, speed, tokens } from './usageFormat';

export const UNATTRIBUTED_LABEL = '未归因（旧记录）';

export const ACCOUNT_WINDOW_HELP: Record<UsageAccountWindow, string> = {
  '5h': '最近 5 小时（按 15 分钟汇总的滚动窗口，不是额度重置周期）',
  '7d': '最近 7 天（含今天）',
  '30d': '最近 30 天（含今天）',
  all: '全部时间的用量',
};

/** The account's name in the table: its alias, else the local part; empty email is unattributed. */
export function accountLabel(account: string, accounts: readonly Account[]): string {
  if (account === '') return UNATTRIBUTED_LABEL;
  const alias = accounts.find((item) => item.email === account)?.alias.trim() ?? '';
  return alias !== '' ? alias : localPart(account);
}

export function accountTitle(account: string, accounts: readonly Account[]): string {
  if (account === '') return '按账号统计之前的旧记录，没有账号信息，无法归属到具体账号';
  const label = accountLabel(account, accounts);
  return label === account ? account : `${label} · ${account}`;
}

/** A window's number: a dash when no request was made, otherwise the short token count. */
export function windowValue(window: UsageAccountWindowTotals): string {
  return window.requests === 0 ? '—' : tokens(window.tokens);
}

export function windowExact(window: UsageAccountWindowTotals): string {
  if (window.requests === 0) return '没有用量';
  return `${count(window.tokens)} tokens`;
}

export function windowDetail(window: UsageAccountWindowTotals): string {
  if (window.requests === 0) return '没有用量';
  const parts = [`${count(window.tokens)} tokens`, `${count(window.requests)} 次请求`];
  if (window.cache_hit !== null) parts.push(`命中缓存 ${percent(window.cache_hit)}`);
  if (window.first_text_wait_seconds !== null) {
    parts.push(`平均响应 ${seconds(window.first_text_wait_seconds)}`);
  }
  if (window.tokens_per_second !== null) {
    parts.push(`生成速度 ${speed(window.tokens_per_second)} tokens/秒`);
  }
  if (window.cost > 0) parts.push(`估算 ${money(window.cost)}`);
  return parts.join(' · ');
}
