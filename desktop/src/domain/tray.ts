/**
 * Formats the account snapshot into a compact summary for the macOS menu bar tray.
 *
 * [INPUT]
 * - bridge/types::TraySummary (POS: 后端桥接口)
 * - domain/quota::AccountSort, HEALTH_TEXT, healthOf, remaining, selectable, sortAccounts (POS: 额度读取与自动选号)
 * - domain/subscription::renewalReminder (POS: 账号订阅档案)
 * - domain/tier::tierMark (POS: 会员类型)
 * - domain/types::Account, AccountsSnapshot (POS: 领域类型)
 * [OUTPUT]
 * - traySummary: 生成托盘菜单摘要
 * [POS] 状态栏摘要。把当前槽位和各账号（按所选排序：有额度的在前或按周限重置时间）的会员等级、额度或
 *       不可用原因以及续费提醒格式化为原生托盘菜单行。
 */

import type { TraySummary } from '../bridge/types';
import type { AccountSort } from './quota';
import { HEALTH_TEXT, healthOf, remaining, selectable, sortAccounts } from './quota';
import { renewalReminder } from './subscription';
import { tierMark } from './tier';
import type { Account, AccountsSnapshot } from './types';

function formatPct(value: number | null): string {
  return value === null ? '—' : `${String(value)}%`;
}

function accountLine(account: Account, isSlot: boolean, now: number): string {
  const health = healthOf(account);
  const mark = isSlot ? '●' : selectable(account) ? '○' : '×';
  const tier = tierMark(account.tier);
  const label = tier ? `${account.email} (${tier.label})` : account.email;
  const reminder = renewalReminder(account.subscription, now);
  const suffix = reminder === null ? '' : ` · ${reminder.label}`;
  if (health === 'ok') {
    const gemini = formatPct(remaining(account.quota, 'gemini', now));
    const claude = formatPct(remaining(account.quota, 'claude', now));
    return `${mark} ${label} · G ${gemini} · C ${claude}${suffix}`;
  }
  return `${mark} ${label} · ${HEALTH_TEXT[health]}${suffix}`;
}

export function traySummary(
  snapshot: AccountsSnapshot,
  now: number,
  updateVersion?: string,
  sort: AccountSort = 'quota',
): TraySummary {
  const active = snapshot.slot_email
    ? snapshot.accounts.find((account) => account.email === snapshot.slot_email)
    : undefined;
  const activeTier = active ? tierMark(active.tier) : null;
  const slotLabel = snapshot.slot_email
    ? `当前槽位：${snapshot.slot_email}${activeTier ? ` (${activeTier.label})` : ''}`
    : '当前槽位：未登录';
  const lines = sortAccounts(snapshot.accounts, null, now, sort).map((account) =>
    accountLine(account, account.email === snapshot.slot_email, now),
  );
  return {
    slot_label: slotLabel,
    lines,
    ...(updateVersion ? { update_label: `发现新版本 v${updateVersion}` } : {}),
  };
}
